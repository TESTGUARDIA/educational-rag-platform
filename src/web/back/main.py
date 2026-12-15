from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Form, BackgroundTasks, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from jose import JWTError, jwt
from passlib.context import CryptContext
import sqlite3, json, datetime, logging, os, shutil, uuid
from contextlib import asynccontextmanager

from src.web.back import services

log = logging.getLogger("testguardai.api")

# ─── CONFIG ────────────────────────────────────────────────────────────────────
SECRET = os.environ.get("JWT_SECRET")
if not SECRET:
    raise RuntimeError("JWT_SECRET manquant — définissez-le dans .env")

ALGO         = "HS256"
DB           = os.environ.get("DB_PATH", "testguard.db")
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
UPLOADS_DIR  = os.environ.get("UPLOADS_DIR", "./uploads")
MAX_PDF_SIZE = 20 * 1024 * 1024  # 20 Mo (ING-01)
os.makedirs(UPLOADS_DIR, exist_ok=True)

NB_QUESTIONS_DEFAUT = int(os.environ.get("NUM_QUESTIONS", "5"))
NB_QUESTIONS_MAX    = 20    # GEN-01 : de 1 à 20 questions par test
SEUIL_PAR_DEFAUT    = 0.5   # rapports enregistrés avant J1, sans seuil de modèle

# Statuts d'une génération lancée en arrière-plan (table Generation)
GENERATION_EN_ATTENTE = "en_attente"
GENERATION_EN_COURS   = "en_cours"
GENERATION_TERMINEE   = "terminée"
GENERATION_ERREUR     = "erreur"

@asynccontextmanager
async def cycle_de_vie(_app):
    """Au démarrage : crée/migre la base, puis précharge les modèles (si demandé)."""
    init_db()
    services.demarrer_prechargement()
    yield

app = FastAPI(title="TestGuardAI API", lifespan=cycle_de_vie)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
pwd    = CryptContext(schemes=["bcrypt"])
oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login")

# ─── DB ────────────────────────────────────────────────────────────────────────
def get_db():
    # check_same_thread=False : FastAPI ouvre la connexion dans un thread du pool
    # mais l'utilise dans la boucle événementielle pour les routes async
    # (ex. POST /documents). Une connexion par requête, jamais partagée.
    con = sqlite3.connect(DB, check_same_thread=False)
    con.row_factory = sqlite3.Row
    try: yield con
    finally: con.close()

ROLES = ("teacher", "student", "admin")

SCHEMA_UTILISATEUR = """
    CREATE TABLE IF NOT EXISTS {nom} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nom TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        mot_de_passe_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('teacher','student','admin')),
        date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );"""

def _migrer_role_admin(con):
    """
    Bases créées avant J2 : la contrainte CHECK n'autorise pas 'admin'. SQLite ne
    permet pas de modifier un CHECK, donc la table est recréée dans une transaction
    (procédure recommandée par SQLite). Idempotent : ne fait rien si déjà migrée.
    """
    sql = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='Utilisateur'").fetchone()
    if not sql or "'admin'" in sql[0]:
        return
    try:
        con.executescript("BEGIN;" + SCHEMA_UTILISATEUR.format(nom="Utilisateur_new") + """
            INSERT INTO Utilisateur_new(id, nom, email, mot_de_passe_hash, role, date_creation)
                SELECT id, nom, email, mot_de_passe_hash, role, date_creation FROM Utilisateur;
            DROP TABLE Utilisateur;
            ALTER TABLE Utilisateur_new RENAME TO Utilisateur;
            COMMIT;""")
        log.info("Migration : rôle 'admin' ajouté à la table Utilisateur")
    except Exception:
        con.rollback()
        raise

def init_db():
    con = sqlite3.connect(DB)
    _migrer_role_admin(con)
    c = con.cursor()
    c.executescript(SCHEMA_UTILISATEUR.format(nom="Utilisateur") + """
    CREATE TABLE IF NOT EXISTS Devoir (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        titre TEXT NOT NULL,
        description TEXT,
        document_pdf_source TEXT,
        date_limite TIMESTAMP,
        cree_par_id INTEGER REFERENCES Utilisateur(id)
    );
    CREATE TABLE IF NOT EXISTS Question (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        devoir_id INTEGER REFERENCES Devoir(id),
        numero_ordre INTEGER,
        enonce TEXT NOT NULL,
        reponse_attendue TEXT,
        points_attribues REAL DEFAULT 1.0
    );
    CREATE TABLE IF NOT EXISTS Soumission (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        devoir_id INTEGER REFERENCES Devoir(id),
        etudiant_id INTEGER REFERENCES Utilisateur(id),
        date_depot TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        statut_global TEXT DEFAULT 'soumis',
        note_finale_humaine REAL
    );
    CREATE TABLE IF NOT EXISTS ReponseEtudiant (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        soumission_id INTEGER REFERENCES Soumission(id),
        question_id INTEGER REFERENCES Question(id),
        texte_etudiant TEXT
    );
    CREATE TABLE IF NOT EXISTS CorrectionAutomatique (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        soumission_id INTEGER REFERENCES Soumission(id),
        note_ia_suggeree REAL,
        statut_correction TEXT DEFAULT 'en_attente',
        commentaires_ia TEXT,
        details TEXT
    );
    CREATE TABLE IF NOT EXISTS RapportDetectionIA (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        soumission_id INTEGER REFERENCES Soumission(id),
        score_ia_global REAL,
        statut_analyse TEXT DEFAULT 'non_analysé',
        details_phrases_suspectes TEXT,
        seuil REAL,
        langue TEXT,
        message TEXT
    );
    CREATE TABLE IF NOT EXISTS Document (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nom_original TEXT NOT NULL,
        chemin_stockage TEXT NOT NULL,
        taille_octets INTEGER NOT NULL,
        uploade_par_id INTEGER REFERENCES Utilisateur(id),
        date_upload TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS Generation (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        devoir_id INTEGER REFERENCES Devoir(id),
        document_id INTEGER REFERENCES Document(id),
        nb_demandees INTEGER NOT NULL,
        statut TEXT NOT NULL DEFAULT 'en_attente',
        nb_generees INTEGER,
        message TEXT,
        date_demande TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        date_debut TIMESTAMP,
        date_fin TIMESTAMP
    );
    """)
    # Migrations : colonnes ajoutées à J1 sur des bases créées avant
    for table, colonne, type_ in (("RapportDetectionIA", "seuil", "REAL"),
                                  ("RapportDetectionIA", "langue", "TEXT"),
                                  ("RapportDetectionIA", "message", "TEXT"),
                                  ("CorrectionAutomatique", "details", "TEXT"),
                                  # Génération : citation du cours (GEN-02), niveaux (GEN-05)
                                  ("Question", "source", "TEXT"),
                                  ("Question", "bloom", "TEXT"),
                                  ("Question", "difficulte", "TEXT")):
        colonnes = [r[1] for r in c.execute(f"PRAGMA table_info({table})")]
        if colonne not in colonnes:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {colonne} {type_}")
    # Une génération en arrière-plan ne survit pas à un redémarrage de l'API : on le dit
    # à l'enseignant au lieu de lui laisser un « en cours » qui ne finira jamais.
    c.execute("""UPDATE Generation SET statut=?, message=?, date_fin=CURRENT_TIMESTAMP
                 WHERE statut IN (?, ?)""",
              (GENERATION_ERREUR, "Interrompue par un redémarrage du serveur — relancez la génération.",
               GENERATION_EN_ATTENTE, GENERATION_EN_COURS))
    _creer_comptes_demo(c)
    _creer_premier_admin(c)
    con.commit()
    con.close()

def _creer_premier_admin(c):
    """Premier administrateur, depuis ADMIN_EMAIL et ADMIN_PASSWORD, s'il n'en existe aucun."""
    if c.execute("SELECT 1 FROM Utilisateur WHERE role='admin'").fetchone():
        return
    email, mot_de_passe = os.environ.get("ADMIN_EMAIL", ""), os.environ.get("ADMIN_PASSWORD", "")
    if not (email and mot_de_passe):
        log.warning("Aucun administrateur : définir ADMIN_EMAIL et ADMIN_PASSWORD pour en créer un")
        return
    if c.execute("SELECT 1 FROM Utilisateur WHERE email=?", (email,)).fetchone():
        c.execute("UPDATE Utilisateur SET role='admin' WHERE email=?", (email,))
    else:
        c.execute("INSERT INTO Utilisateur(nom,email,mot_de_passe_hash,role) VALUES(?,?,?,'admin')",
                  ("Administrateur", email, pwd.hash(mot_de_passe)))
    log.info("Premier administrateur créé")

# Comptes de démonstration (ENF-03) : jamais créés par défaut, jamais de mot de passe
# dans le code. Il faut DEMO_SEED=1 et DEMO_PASSWORD dans .env.
COMPTES_DEMO = [
    ("Marie Dupont",  "marie.dupont@testguard.ai",  "teacher"),
    ("Lucas Moreau",  "lucas.moreau@testguard.ai",  "student"),
    ("Emma Lefebvre", "emma.lefebvre@testguard.ai", "student"),
    ("Hugo Bernard",  "hugo.bernard@testguard.ai",  "student"),
    ("Chloé Martin",  "chloe.martin@testguard.ai",  "student"),
]

def _creer_comptes_demo(c):
    """Crée les comptes et le devoir de démonstration, une seule fois, si demandé."""
    if os.environ.get("DEMO_SEED") != "1":
        return
    mot_de_passe = os.environ.get("DEMO_PASSWORD", "")
    if not mot_de_passe:
        log.warning("DEMO_SEED=1 mais DEMO_PASSWORD est vide : comptes de démo non créés")
        return
    if c.execute("SELECT 1 FROM Utilisateur WHERE email=?", (COMPTES_DEMO[0][1],)).fetchone():
        return                                     # déjà créés lors d'un démarrage précédent
    h = pwd.hash(mot_de_passe)
    c.executemany("INSERT INTO Utilisateur(nom,email,mot_de_passe_hash,role) VALUES(?,?,?,?)",
                  [(nom, email, h, role) for nom, email, role in COMPTES_DEMO])
    ids = {email: c.execute("SELECT id FROM Utilisateur WHERE email=?", (email,)).fetchone()[0]
           for _, email, _ in COMPTES_DEMO}
    # Seed devoir
    c.execute("INSERT INTO Devoir(titre,description,date_limite,cree_par_id) VALUES(?,?,?,?)",
              ("Mathématiques – Intégrales", "Calcul intégral et sommes de Riemann",
               "2027-06-30 23:59:00", ids["marie.dupont@testguard.ai"]))
    devoir_id = c.lastrowid
    questions = [
        ("Définissez l'intégrale de Riemann.", "Limite des sommes de Riemann quand n→∞", 4.0),
        ("Calculez ∫₀¹ x² dx.", "1/3", 6.0),
        ("Énoncer le théorème fondamental de l'analyse.", "F'(x)=f(x) si F=∫f", 5.0),
        ("Donnez un exemple d'application des intégrales.", "Aire sous une courbe, etc.", 5.0),
    ]
    for i, (e, r, p) in enumerate(questions, 1):
        c.execute("INSERT INTO Question(devoir_id,numero_ordre,enonce,reponse_attendue,points_attribues) VALUES(?,?,?,?,?)",
                  (devoir_id, i, e, r, p))
    students = [("lucas.moreau@testguard.ai", 17, 2), ("emma.lefebvre@testguard.ai", None, 84),
                ("hugo.bernard@testguard.ai", None, 12), ("chloe.martin@testguard.ai", 15, 5)]
    for email, note, ia_score in students:
        c.execute("INSERT INTO Soumission(devoir_id,etudiant_id,statut_global,note_finale_humaine) VALUES(?,?,?,?)",
                  (devoir_id, ids[email], 'noté' if note else 'soumis', note))
        s_id = c.lastrowid
        c.execute("INSERT INTO RapportDetectionIA(soumission_id,score_ia_global,statut_analyse) VALUES(?,?,?)",
                  (s_id, ia_score/100, 'analysé'))
        if note:
            c.execute("INSERT INTO CorrectionAutomatique(soumission_id,note_ia_suggeree,statut_correction,commentaires_ia) VALUES(?,?,?,?)",
                      (s_id, note-0.5, 'validé', 'Réponses cohérentes et bien structurées.'))

# ─── AUTH ───────────────────────────────────────────────────────────────────────
def make_tokens(uid: int, role: str):
    """Génère un access token (15 min) et un refresh token (7 jours)."""
    now = datetime.datetime.utcnow()
    access = jwt.encode(
        {"sub": str(uid), "role": role, "type": "access",
         "exp": now + datetime.timedelta(minutes=15)},
        SECRET, ALGO
    )
    refresh = jwt.encode(
        {"sub": str(uid), "role": role, "type": "refresh",
         "exp": now + datetime.timedelta(days=7)},
        SECRET, ALGO
    )
    return access, refresh

def current_user(token: str = Depends(oauth2), db=Depends(get_db)):
    try:
        payload = jwt.decode(token, SECRET, algorithms=[ALGO])
        if payload.get("type") != "access":
            raise HTTPException(401, "Type de token invalide")
        uid = int(payload["sub"])
    except JWTError:
        raise HTTPException(status_code=401, detail="Token invalide ou expiré")
    row = db.execute("SELECT * FROM Utilisateur WHERE id=?", (uid,)).fetchone()
    if not row:                     # compte supprimé : le jeton ne vaut plus rien
        raise HTTPException(401, "Utilisateur introuvable — reconnexion requise")
    return dict(row)

def exiger_role(*roles):
    """
    Dépendance FastAPI : 403 si le rôle de l'utilisateur n'est pas autorisé (WEB-02).
    Le rôle est relu en base à chaque requête : un changement de rôle par un
    administrateur s'applique sans attendre l'expiration du jeton.
    """
    def verifier(u=Depends(current_user)):
        if u["role"] not in roles:
            raise HTTPException(403, "Accès refusé pour ce rôle")
        return u
    return verifier

enseignant = exiger_role("teacher")
etudiant   = exiger_role("student")
admin      = exiger_role("admin")

# ─── SCHEMAS ────────────────────────────────────────────────────────────────────
class GradeIn(BaseModel):
    note: float

class DevoirIn(BaseModel):
    titre: str
    description: str = ""
    date_limite: str = ""

class ReponseIn(BaseModel):
    question_id: int
    texte: str

class SoumissionIn(BaseModel):
    devoir_id: int
    reponses: list[ReponseIn]

class RefreshIn(BaseModel):
    refresh_token: str

# ─── ROUTES AUTH ────────────────────────────────────────────────────────────────
@app.post("/auth/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)):
    row = db.execute("SELECT * FROM Utilisateur WHERE email=?", (form.username,)).fetchone()
    if not row or not pwd.verify(form.password, row["mot_de_passe_hash"]):
        raise HTTPException(401, "Identifiants incorrects")
    access, refresh = make_tokens(row["id"], row["role"])
    return {
        "access_token":  access,
        "refresh_token": refresh,
        "token_type":    "bearer",
        "role":          row["role"],
        "nom":           row["nom"],
        "id":            row["id"],
    }

@app.post("/auth/refresh")
def refresh_token(body: RefreshIn, db=Depends(get_db)):
    """Émet un nouvel access token à partir d'un refresh token valide."""
    try:
        payload = jwt.decode(body.refresh_token, SECRET, algorithms=[ALGO])
        if payload.get("type") != "refresh":
            raise HTTPException(401, "Token de refresh invalide")
        uid  = int(payload["sub"])
    except JWTError:
        raise HTTPException(401, "Refresh token expiré ou invalide — reconnexion requise")
    # Compte supprimé ou rôle changé depuis : on relit la base plutôt que le jeton
    row = db.execute("SELECT role FROM Utilisateur WHERE id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(401, "Utilisateur introuvable — reconnexion requise")
    access, new_refresh = make_tokens(uid, row["role"])
    return {"access_token": access, "refresh_token": new_refresh, "token_type": "bearer"}

@app.get("/me")
def me(u=Depends(current_user)):
    return u

# ─── DEVOIRS ────────────────────────────────────────────────────────────────────
@app.get("/devoirs")
def list_devoirs(u=Depends(current_user), db=Depends(get_db)):
    if u["role"] == "teacher":
        rows = db.execute("SELECT * FROM Devoir WHERE cree_par_id=?", (u["id"],)).fetchall()
    else:
        rows = db.execute("SELECT * FROM Devoir").fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["questions"] = [_question_visible(q, u) for q in db.execute(
            "SELECT * FROM Question WHERE devoir_id=?", (r["id"],)).fetchall()]
        result.append(d)
    return result

def _question_visible(q, u) -> dict:
    """Un étudiant ne reçoit jamais la réponse attendue ni la citation du cours qui la contient (WEB-02)."""
    d = dict(q)
    if u["role"] == "student":
        d.pop("reponse_attendue", None)
        d.pop("source", None)
    return d

@app.post("/devoirs")
def create_devoir(body: DevoirIn, u=Depends(enseignant), db=Depends(get_db)):
    c = db.cursor()
    c.execute("INSERT INTO Devoir(titre,description,date_limite,cree_par_id) VALUES(?,?,?,?)",
              (body.titre, body.description, body.date_limite, u["id"]))
    db.commit()
    return {"id": c.lastrowid, "message": "Devoir créé"}

@app.get("/devoirs/{did}/questions")
def get_questions(did: int, db=Depends(get_db), u=Depends(current_user)):
    return [_question_visible(r, u) for r in db.execute(
        "SELECT * FROM Question WHERE devoir_id=? ORDER BY numero_ordre", (did,)).fetchall()]

def _enregistrer_pdf(db, nom: str, contenu: bytes, uid: int) -> int:
    """Écrit le PDF dans UPLOADS_DIR et l'enregistre dans Document. Retourne son id."""
    chemin = os.path.join(UPLOADS_DIR, f"{uuid.uuid4().hex}.pdf")
    with open(chemin, "wb") as out:
        out.write(contenu)
    c = db.execute(
        "INSERT INTO Document(nom_original, chemin_stockage, taille_octets, uploade_par_id) VALUES(?,?,?,?)",
        (nom, chemin, len(contenu), uid))
    return c.lastrowid

def _ajouter_questions(db, did: int, document_id: int, generees: list[dict]) -> None:
    """Ajoute les questions générées à la suite de celles du devoir (sans valider la transaction)."""
    dernier = db.execute("SELECT COALESCE(MAX(numero_ordre), 0) FROM Question WHERE devoir_id=?",
                         (did,)).fetchone()[0]
    for i, q in enumerate(generees, dernier + 1):
        db.execute("""INSERT INTO Question(devoir_id, numero_ordre, enonce, reponse_attendue,
                      points_attribues, source, bloom, difficulte) VALUES(?,?,?,?,1.0,?,?,?)""",
                   (did, i, q["question"], q["reponse"],
                    q.get("source"), q.get("bloom"), q.get("difficulte")))
    db.execute("UPDATE Devoir SET document_pdf_source=? WHERE id=?", (str(document_id), did))

def _questions_du_devoir(db, did: int) -> list[dict]:
    return [dict(r) for r in db.execute(
        "SELECT * FROM Question WHERE devoir_id=? ORDER BY numero_ordre", (did,)).fetchall()]

def _message_echec_generation(e: Exception) -> str:
    """Message affiché à l'enseignant quand la génération échoue en arrière-plan."""
    nom = type(e).__name__
    if isinstance(e, (ConnectionError, TimeoutError)) or "Connect" in nom or "Timeout" in nom:
        return ("Le service de génération est injoignable ou trop lent pour le moment "
                f"({nom}) — réessayez plus tard.")
    return f"Génération impossible : {nom} : {e}"

def _generer_en_arriere_plan(gid: int, did: int, document_id: int,
                             contenu: bytes, nom: str, nb_questions: int) -> None:
    """
    Génération lancée par POST /devoirs/{did}/generer avec arriere_plan=true.
    Connexion SQLite propre au thread ; aucune transaction n'est ouverte pendant l'appel
    au modèle (plusieurs minutes), pour ne pas bloquer les autres écritures.
    """
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        con.execute("UPDATE Generation SET statut=?, date_debut=CURRENT_TIMESTAMP WHERE id=?",
                    (GENERATION_EN_COURS, gid))
        con.commit()
        try:
            generees = services.generer_questions(contenu, nom, nb_questions)
        except Exception as e:
            log.exception("Génération en arrière-plan impossible (devoir %s)", did)
            statut, message, generees = GENERATION_ERREUR, _message_echec_generation(e), []
        else:
            if generees:
                statut, message = GENERATION_TERMINEE, None
            else:
                statut = GENERATION_ERREUR
                message = "Le modèle n'a produit aucune question exploitable — réessayez."
        if generees:
            _ajouter_questions(con, did, document_id, generees)
        con.execute("""UPDATE Generation SET statut=?, nb_generees=?, message=?,
                       date_fin=CURRENT_TIMESTAMP WHERE id=?""",
                    (statut, len(generees), message, gid))
        con.commit()
    except Exception:
        log.exception("Suivi de la génération %s impossible", gid)
    finally:
        con.close()

def _generation_visible(db, gid: int, u) -> dict:
    """Une génération, si elle porte sur un devoir de cet enseignant (sinon 404)."""
    g = db.execute("""SELECT g.* FROM Generation g JOIN Devoir d ON g.devoir_id=d.id
                      WHERE g.id=? AND d.cree_par_id=?""", (gid, u["id"])).fetchone()
    if not g:
        raise HTTPException(404, "Génération introuvable ou accès refusé")
    return dict(g)

@app.post("/devoirs/{did}/generer")
def generer_devoir(
    did: int,
    reponse: Response,
    taches: BackgroundTasks,
    fichier: UploadFile | None = File(None),
    document_id: int | None = Form(None),
    nb_questions: int = Form(NB_QUESTIONS_DEFAUT),
    arriere_plan: bool = Form(False),
    u=Depends(enseignant),
    db=Depends(get_db),
):
    """
    Génère les questions d'un devoir à partir d'un cours PDF (pôle Génération).
    Le PDF est soit envoyé (`fichier`), soit déjà déposé (`document_id`).
    Les questions sont ajoutées à la suite de celles du devoir.

    - `arriere_plan=false` (défaut) : route synchrone, la réponse contient les questions.
      La génération (Ollama) prend de quelques secondes à quelques minutes.
    - `arriere_plan=true` : réponse immédiate (202) avec `generation_id` ; l'état et les
      questions se lisent ensuite sur GET /generations/{generation_id}.
    """
    devoir = db.execute("SELECT * FROM Devoir WHERE id=?", (did,)).fetchone()
    if not devoir or devoir["cree_par_id"] != u["id"]:
        raise HTTPException(404, "Devoir introuvable ou accès refusé")
    if not 1 <= nb_questions <= NB_QUESTIONS_MAX:
        raise HTTPException(400, f"nb_questions doit être entre 1 et {NB_QUESTIONS_MAX}")

    if fichier is not None:
        contenu = fichier.file.read(MAX_PDF_SIZE + 1)
        nom = fichier.filename or "cours.pdf"
        try:
            services.verifier_pdf(contenu, nom)        # ING-01 : signature, taille, pages
        except ValueError as e:
            raise HTTPException(400, str(e))
        document_id = _enregistrer_pdf(db, nom, contenu, u["id"])
    elif document_id is not None:
        doc = db.execute("SELECT * FROM Document WHERE id=? AND uploade_par_id=?",
                         (document_id, u["id"])).fetchone()
        if not doc or not os.path.exists(doc["chemin_stockage"]):
            raise HTTPException(404, "Document introuvable ou accès refusé")
        with open(doc["chemin_stockage"], "rb") as f:
            contenu = f.read()
        nom = doc["nom_original"]
    else:
        raise HTTPException(400, "Envoyez un PDF (fichier) ou l'id d'un document déposé (document_id)")

    if arriere_plan:
        c = db.execute("INSERT INTO Generation(devoir_id, document_id, nb_demandees, statut) VALUES(?,?,?,?)",
                       (did, document_id, nb_questions, GENERATION_EN_ATTENTE))
        db.commit()     # le document et la génération existent avant que la tâche ne démarre
        gid = c.lastrowid
        taches.add_task(_generer_en_arriere_plan, gid, did, document_id, contenu, nom, nb_questions)
        reponse.status_code = status.HTTP_202_ACCEPTED
        return {"generation_id": gid, "devoir_id": did, "document_id": document_id,
                "statut": GENERATION_EN_ATTENTE}

    try:
        generees = services.generer_questions(contenu, nom, nb_questions)
    except Exception as e:
        log.exception("Génération impossible pour le devoir %s", did)
        raise HTTPException(502, f"Génération impossible : {type(e).__name__} : {e}")
    if not generees:
        raise HTTPException(502, "Le modèle n'a produit aucune question exploitable — réessayez.")

    _ajouter_questions(db, did, document_id, generees)
    db.commit()
    return {"devoir_id": did, "document_id": document_id,
            "nb_generees": len(generees), "questions": _questions_du_devoir(db, did)}

@app.get("/generations/{gid}")
def get_generation(gid: int, u=Depends(enseignant), db=Depends(get_db)):
    """État d'une génération lancée en arrière-plan ; une fois terminée, les questions du devoir."""
    g = _generation_visible(db, gid, u)
    if g["statut"] == GENERATION_TERMINEE:
        g["questions"] = _questions_du_devoir(db, g["devoir_id"])
    return g

@app.get("/devoirs/{did}/generations")
def list_generations(did: int, u=Depends(enseignant), db=Depends(get_db)):
    """Générations d'un devoir, de la plus récente à la plus ancienne (reprise après rechargement)."""
    devoir = db.execute("SELECT cree_par_id FROM Devoir WHERE id=?", (did,)).fetchone()
    if not devoir or devoir["cree_par_id"] != u["id"]:
        raise HTTPException(404, "Devoir introuvable ou accès refusé")
    return [dict(r) for r in db.execute(
        "SELECT * FROM Generation WHERE devoir_id=? ORDER BY id DESC LIMIT 20", (did,)).fetchall()]

# ─── SOUMISSIONS ────────────────────────────────────────────────────────────────
@app.get("/soumissions")
def list_soumissions(devoir_id: int = None, u=Depends(current_user), db=Depends(get_db)):
    if u["role"] == "teacher":
        # Un enseignant ne voit que les copies de SES devoirs (WEB-02, registre RGPD T2)
        q      = ("SELECT s.*, u.nom as etudiant_nom FROM Soumission s "
                  "JOIN Utilisateur u ON s.etudiant_id=u.id "
                  "JOIN Devoir d ON s.devoir_id=d.id WHERE d.cree_par_id=?")
        params = (u["id"],)
        if devoir_id:
            q      += " AND s.devoir_id=?"
            params += (devoir_id,)
    else:
        q      = "SELECT s.*, u.nom as etudiant_nom FROM Soumission s JOIN Utilisateur u ON s.etudiant_id=u.id WHERE s.etudiant_id=?"
        params = (u["id"],)
    rows = [dict(r) for r in db.execute(q, params).fetchall()]
    for r in rows:
        ia   = db.execute("SELECT * FROM RapportDetectionIA WHERE soumission_id=?",    (r["id"],)).fetchone()
        corr = db.execute("SELECT * FROM CorrectionAutomatique WHERE soumission_id=?", (r["id"],)).fetchone()
        r["ia"]         = dict(ia)   if ia   else None
        r["correction"] = dict(corr) if corr else None
    return rows

def _textes_soumission(db, sid: int) -> list[str]:
    return [r["texte_etudiant"] or "" for r in db.execute(
        "SELECT texte_etudiant FROM ReponseEtudiant WHERE soumission_id=? ORDER BY id", (sid,))]

def _enregistrer_detection(db, sid: int, res: dict) -> None:
    """Crée ou met à jour le rapport de détection d'une soumission."""
    valeurs = (res.get("score"), res["statut"],
               json.dumps(res.get("phrases", []), ensure_ascii=False),
               res.get("seuil"), res.get("langue"),
               res.get("raison") or " ".join(res.get("avertissements", [])) or None)
    if db.execute("SELECT id FROM RapportDetectionIA WHERE soumission_id=?", (sid,)).fetchone():
        db.execute("""UPDATE RapportDetectionIA SET score_ia_global=?, statut_analyse=?,
                      details_phrases_suspectes=?, seuil=?, langue=?, message=?
                      WHERE soumission_id=?""", (*valeurs, sid))
    else:
        db.execute("""INSERT INTO RapportDetectionIA(score_ia_global, statut_analyse,
                      details_phrases_suspectes, seuil, langue, message, soumission_id)
                      VALUES(?,?,?,?,?,?,?)""", (*valeurs, sid))
    db.commit()

def _analyser_en_arriere_plan(sid: int) -> None:
    """Détection IA lancée après le dépôt d'une copie (connexion SQLite propre au thread)."""
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        _enregistrer_detection(con, sid, services.detecter_ia(_textes_soumission(con, sid)))
    except Exception:
        log.exception("Détection IA en arrière-plan impossible (soumission %s)", sid)
    finally:
        con.close()

@app.post("/soumissions")
def submit(body: SoumissionIn, taches: BackgroundTasks,
           u=Depends(etudiant), db=Depends(get_db)):
    if not db.execute("SELECT id FROM Devoir WHERE id=?", (body.devoir_id,)).fetchone():
        raise HTTPException(404, "Devoir introuvable")
    c = db.cursor()
    c.execute("INSERT INTO Soumission(devoir_id,etudiant_id,statut_global) VALUES(?,?,?)",
              (body.devoir_id, u["id"], "soumis"))
    s_id = c.lastrowid
    for r in body.reponses:
        c.execute("INSERT INTO ReponseEtudiant(soumission_id,question_id,texte_etudiant) VALUES(?,?,?)",
                  (s_id, r.question_id, r.texte))
    # Détection IA (pôle Évaluation) après la réponse : l'étudiant n'attend pas le modèle
    c.execute("INSERT INTO RapportDetectionIA(soumission_id,statut_analyse) VALUES(?,?)",
              (s_id, "en_cours"))
    db.commit()
    taches.add_task(_analyser_en_arriere_plan, s_id)
    return {"id": s_id, "statut_analyse": "en_cours"}

def _copie_de_l_enseignant(db, sid: int, u: dict) -> None:
    """
    404 si la copie n'existe pas ; 403 si elle appartient au devoir d'un autre enseignant
    (WEB-02, registre RGPD T2 : « accès : l'enseignant du devoir »).
    """
    row = db.execute("""SELECT d.cree_par_id FROM Soumission s
                        LEFT JOIN Devoir d ON s.devoir_id = d.id WHERE s.id=?""", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "Soumission introuvable")
    if row["cree_par_id"] != u["id"]:
        raise HTTPException(403, "Accès refusé : cette copie appartient au devoir d'un autre enseignant")

@app.post("/soumissions/{sid}/corriger-auto")
def corriger_auto(sid: int, u=Depends(enseignant), db=Depends(get_db)):
    """
    Note suggérée par le pôle Évaluation : chaque réponse reçoit un score [0, 1]
    pondéré par les points de la question, ramené sur 20. L'enseignant valide
    ensuite avec /soumissions/{sid}/noter.
    """
    _copie_de_l_enseignant(db, sid, u)
    lignes = db.execute("""
        SELECT re.question_id, re.texte_etudiant, q.enonce, q.reponse_attendue,
               q.points_attribues, q.numero_ordre
        FROM ReponseEtudiant re JOIN Question q ON re.question_id = q.id
        WHERE re.soumission_id = ? ORDER BY q.numero_ordre""", (sid,)).fetchall()

    details, obtenus, total = [], 0.0, 0.0
    try:
        for l in lignes:
            if not (l["reponse_attendue"] or "").strip():
                details.append({"question_id": l["question_id"], "numero": l["numero_ordre"],
                                "statut": "non_corrigée", "raison": "Pas de réponse attendue"})
                continue
            pts = float(l["points_attribues"] or 1.0)
            r = services.corriger_reponse(l["enonce"], l["texte_etudiant"] or "", l["reponse_attendue"])
            obtenus += r["score"] * pts
            total += pts
            details.append({"question_id": l["question_id"], "numero": l["numero_ordre"],
                            "score": round(r["score"], 4), "correct": r["correct"],
                            "verdict": r["verdict"], "points": pts,
                            "points_obtenus": round(r["score"] * pts, 2)})
    except Exception as e:
        log.exception("Correction automatique impossible (soumission %s)", sid)
        raise HTTPException(502, f"Correction impossible : {type(e).__name__} : {e}")
    if total == 0:
        raise HTTPException(400, "Aucune question corrigeable (réponses attendues manquantes)")

    note = round(obtenus / total * 20 * 2) / 2          # au demi-point, comme la saisie
    n_ok = sum(1 for d in details if d.get("correct"))
    n_corr = sum(1 for d in details if "score" in d)
    commentaire = f"{n_ok}/{n_corr} réponse(s) jugée(s) correcte(s) par la correction automatique."
    valeurs = (note, "en_attente", commentaire, json.dumps(details, ensure_ascii=False))
    if db.execute("SELECT id FROM CorrectionAutomatique WHERE soumission_id=?", (sid,)).fetchone():
        db.execute("""UPDATE CorrectionAutomatique SET note_ia_suggeree=?, statut_correction=?,
                      commentaires_ia=?, details=? WHERE soumission_id=?""", (*valeurs, sid))
    else:
        db.execute("""INSERT INTO CorrectionAutomatique(note_ia_suggeree, statut_correction,
                      commentaires_ia, details, soumission_id) VALUES(?,?,?,?,?)""", (*valeurs, sid))
    db.commit()
    return {"soumission_id": sid, "note_ia_suggeree": note, "commentaires_ia": commentaire,
            "details": details}

@app.post("/soumissions/{sid}/noter")
def noter(sid: int, body: GradeIn, u=Depends(enseignant), db=Depends(get_db)):
    _copie_de_l_enseignant(db, sid, u)
    db.execute("UPDATE Soumission SET note_finale_humaine=?, statut_global='noté' WHERE id=?",
               (body.note, sid))
    db.execute("UPDATE CorrectionAutomatique SET statut_correction='validé' WHERE soumission_id=?", (sid,))
    db.commit()
    return {"ok": True}

@app.post("/soumissions/{sid}/analyser-ia")
def analyser_ia(sid: int, u=Depends(enseignant), db=Depends(get_db)):
    _copie_de_l_enseignant(db, sid, u)
    res = services.detecter_ia(_textes_soumission(db, sid))
    _enregistrer_detection(db, sid, res)
    return {"statut_analyse": res["statut"], "score_ia_global": res.get("score"),
            "seuil": res.get("seuil"), "langue": res.get("langue"),
            "phrases": res.get("phrases", []), "message": res.get("raison")
            or " ".join(res.get("avertissements", [])) or None}

@app.get("/soumissions/{sid}/reponses")
def get_reponses(sid: int, u=Depends(exiger_role("teacher", "student")), db=Depends(get_db)):
    """Réponses d'une copie : l'enseignant qui a créé le devoir, ou l'étudiant auteur de la copie."""
    sub = db.execute("""SELECT s.etudiant_id, d.cree_par_id FROM Soumission s
                        LEFT JOIN Devoir d ON s.devoir_id = d.id WHERE s.id=?""", (sid,)).fetchone()
    if not sub:
        raise HTTPException(404, "Soumission introuvable")
    if u["role"] == "student" and sub["etudiant_id"] != u["id"]:
        raise HTTPException(403, "Accès refusé à la copie d'un autre étudiant")
    if u["role"] == "teacher":
        _copie_de_l_enseignant(db, sid, u)
    rows = db.execute("""
        SELECT re.*, q.enonce, q.numero_ordre, q.points_attribues
        FROM ReponseEtudiant re
        JOIN Question q ON re.question_id = q.id
        WHERE re.soumission_id = ?
        ORDER BY q.numero_ordre
    """, (sid,)).fetchall()
    return [dict(r) for r in rows]

# ─── DOCUMENTS (upload PDF) ─────────────────────────────────────────────────────
@app.post("/documents")
async def upload_documents(
    files: list[UploadFile] = File(...),
    u=Depends(enseignant),
    db=Depends(get_db)
):
    """
    Upload jusqu'à 10 fichiers PDF simultanément (≤ 20 Mo et ≤ 300 pages chacun).
    Chaque fichier est vérifié par sa signature et par son ouverture, indépendamment
    de son extension (ING-01 / ENF-03).
    """
    if len(files) > 10:
        raise HTTPException(400, "Maximum 10 fichiers par envoi")

    saved = []
    errors = []

    for f in files:
        # ING-01 : signature %PDF-, PDF réellement lisible, ≤ 20 Mo, ≤ 300 pages
        contenu = await f.read(MAX_PDF_SIZE + 1)
        try:
            services.verifier_pdf(contenu, f.filename or "cours.pdf")
        except ValueError as e:
            errors.append({"fichier": f.filename, "erreur": str(e)})
            continue

        # Sauvegarder avec un nom unique pour éviter les collisions
        nom_safe  = f"{uuid.uuid4().hex}.pdf"         # jamais l'extension fournie par le client
        chemin    = os.path.join(UPLOADS_DIR, nom_safe)
        with open(chemin, "wb") as out:
            out.write(contenu)

        # Enregistrer en base
        c = db.cursor()
        c.execute(
            "INSERT INTO Document(nom_original, chemin_stockage, taille_octets, uploade_par_id) VALUES(?,?,?,?)",
            (f.filename, chemin, len(contenu), u["id"])
        )
        db.commit()
        saved.append({"id": c.lastrowid, "nom": f.filename, "taille": len(contenu)})

    return {
        "sauvegardes": saved,
        "erreurs":     errors,
        "message":     f"{len(saved)} fichier(s) uploadé(s), {len(errors)} erreur(s)"
    }

@app.get("/documents")
def list_documents(u=Depends(enseignant), db=Depends(get_db)):
    """Liste les documents uploadés par l'enseignant connecté."""
    rows = db.execute(
        "SELECT id, nom_original, taille_octets, date_upload FROM Document WHERE uploade_par_id=? ORDER BY date_upload DESC",
        (u["id"],)
    ).fetchall()
    return [dict(r) for r in rows]

@app.delete("/documents/{doc_id}")
def delete_document(doc_id: int, u=Depends(enseignant), db=Depends(get_db)):
    """Supprime un document (fichier + entrée BDD)."""
    row = db.execute(
        "SELECT * FROM Document WHERE id=? AND uploade_par_id=?", (doc_id, u["id"])
    ).fetchone()
    if not row:
        raise HTTPException(404, "Document introuvable ou accès refusé")
    # Supprimer le fichier physique
    if os.path.exists(row["chemin_stockage"]):
        os.remove(row["chemin_stockage"])
    db.execute("DELETE FROM Document WHERE id=?", (doc_id,))
    db.commit()
    return {"ok": True, "message": f"Document {row['nom_original']} supprimé"}

# ─── STATS ──────────────────────────────────────────────────────────────────────
@app.get("/stats")
def stats(u=Depends(exiger_role("teacher", "admin")), db=Depends(get_db)):
    """
    Tableau de bord. Un enseignant ne compte que les copies de SES devoirs (WEB-02) ;
    l'administrateur garde la vue globale.
    """
    if u["role"] == "admin":
        copies, params = "SELECT id FROM Soumission", ()
    else:
        copies = ("SELECT s.id FROM Soumission s JOIN Devoir d ON s.devoir_id = d.id "
                  "WHERE d.cree_par_id = ?")
        params = (u["id"],)
    total    = db.execute(f"SELECT COUNT(*) FROM Soumission WHERE id IN ({copies})", params).fetchone()[0]
    # Seuil appris par le modèle de détection (faux positifs bornés), pas 0.5
    detected = db.execute(
        "SELECT COUNT(*) FROM RapportDetectionIA WHERE statut_analyse='analysé' "
        f"AND score_ia_global >= COALESCE(seuil, ?) AND soumission_id IN ({copies})",
        (SEUIL_PAR_DEFAUT, *params)).fetchone()[0]
    avg_row  = db.execute("SELECT AVG(note_finale_humaine) FROM Soumission "
                          f"WHERE note_finale_humaine IS NOT NULL AND id IN ({copies})", params).fetchone()[0]
    pending  = db.execute(f"SELECT COUNT(*) FROM Soumission WHERE statut_global='soumis' AND id IN ({copies})",
                          params).fetchone()[0]
    return {"total": total, "detected": detected, "moyenne": round(avg_row or 0, 1), "pending": pending}

# ─── ADMINISTRATION (CDC §4, WEB-02, ENF-02, ENF-13) ───────────────────────────
class UtilisateurIn(BaseModel):
    nom: str
    email: str
    role: str
    mot_de_passe: str

class RoleIn(BaseModel):
    role: str

def _verifier_role(role: str):
    if role not in ROLES:
        raise HTTPException(400, f"Rôle inconnu — attendu : {', '.join(ROLES)}")

def _dernier_admin(db, uid: int) -> bool:
    """Vrai si uid est le seul administrateur restant."""
    admins = [r["id"] for r in db.execute("SELECT id FROM Utilisateur WHERE role='admin'")]
    return admins == [uid]

def _utilisateur_ou_404(db, uid: int):
    row = db.execute("SELECT id, nom, email, role FROM Utilisateur WHERE id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(404, "Utilisateur introuvable")
    return row

@app.get("/admin/utilisateurs")
def admin_lister(u=Depends(admin), db=Depends(get_db)):
    """Comptes de la plateforme, sans les hash de mot de passe."""
    return [dict(r) for r in db.execute(
        "SELECT id, nom, email, role, date_creation FROM Utilisateur ORDER BY id")]

@app.post("/admin/utilisateurs", status_code=201)
def admin_creer(body: UtilisateurIn, u=Depends(admin), db=Depends(get_db)):
    _verifier_role(body.role)
    if len(body.mot_de_passe) < 8:
        raise HTTPException(400, "Mot de passe initial trop court (8 caractères minimum)")
    if db.execute("SELECT 1 FROM Utilisateur WHERE email=?", (body.email,)).fetchone():
        raise HTTPException(409, "Un compte existe déjà avec cet e-mail")
    c = db.execute("INSERT INTO Utilisateur(nom,email,mot_de_passe_hash,role) VALUES(?,?,?,?)",
                   (body.nom, body.email, pwd.hash(body.mot_de_passe), body.role))
    db.commit()
    return {"id": c.lastrowid, "nom": body.nom, "email": body.email, "role": body.role}

@app.patch("/admin/utilisateurs/{uid}/role")
def admin_changer_role(uid: int, body: RoleIn, u=Depends(admin), db=Depends(get_db)):
    _verifier_role(body.role)
    cible = _utilisateur_ou_404(db, uid)
    if cible["role"] == "admin" and body.role != "admin" and _dernier_admin(db, uid):
        raise HTTPException(409, "Impossible de retirer le dernier administrateur")
    db.execute("UPDATE Utilisateur SET role=? WHERE id=?", (body.role, uid))
    db.commit()
    return {"id": uid, "role": body.role}

@app.delete("/admin/utilisateurs/{uid}/donnees")
def admin_supprimer_donnees(uid: int, u=Depends(admin), db=Depends(get_db)):
    """
    Suppression sur demande (ENF-02, ENF-13) : copies, réponses, corrections,
    rapports de détection et fichiers déposés par l'utilisateur, puis son compte.
    Les devoirs qu'il a créés sont conservés (ils portent les copies d'autres
    étudiants) mais détachés de son compte.
    """
    cible = _utilisateur_ou_404(db, uid)
    if cible["role"] == "admin" and _dernier_admin(db, uid):
        raise HTTPException(409, "Impossible de supprimer le dernier administrateur")

    sids = [r["id"] for r in db.execute("SELECT id FROM Soumission WHERE etudiant_id=?", (uid,))]
    marques = ",".join("?" * len(sids))
    compte = {"soumissions": len(sids), "reponses": 0, "corrections": 0, "rapports_ia": 0}
    if sids:
        for table, cle in (("ReponseEtudiant", "reponses"), ("CorrectionAutomatique", "corrections"),
                           ("RapportDetectionIA", "rapports_ia")):
            compte[cle] = db.execute(
                f"DELETE FROM {table} WHERE soumission_id IN ({marques})", sids).rowcount
        db.execute(f"DELETE FROM Soumission WHERE id IN ({marques})", sids)

    chemins = [r["chemin_stockage"] for r in db.execute(
        "SELECT chemin_stockage FROM Document WHERE uploade_par_id=?", (uid,))]
    compte["documents"] = db.execute("DELETE FROM Document WHERE uploade_par_id=?", (uid,)).rowcount
    compte["devoirs_detaches"] = db.execute(
        "UPDATE Devoir SET cree_par_id=NULL WHERE cree_par_id=?", (uid,)).rowcount
    db.execute("DELETE FROM Utilisateur WHERE id=?", (uid,))
    db.commit()

    # Fichiers effacés après la validation en base : pas de fichier perdu si la transaction échoue
    compte["fichiers"] = 0
    for chemin in chemins:
        if os.path.exists(chemin):
            os.remove(chemin)
            compte["fichiers"] += 1
    log.info("Données de l'utilisateur %s supprimées sur demande : %s", uid, compte)
    return {"utilisateur_id": uid, "supprime": compte}

@app.get("/admin/stockage")
def admin_stockage(u=Depends(admin), db=Depends(get_db)):
    """Supervision du stockage : volumes en base et taille du dossier d'uploads."""
    taille = 0
    for racine, _, fichiers in os.walk(UPLOADS_DIR):
        taille += sum(os.path.getsize(os.path.join(racine, f)) for f in fichiers)
    roles = {r["role"]: r["n"] for r in db.execute(
        "SELECT role, COUNT(*) AS n FROM Utilisateur GROUP BY role")}
    return {
        "utilisateurs":   roles,
        "documents":      db.execute("SELECT COUNT(*) FROM Document").fetchone()[0],
        "soumissions":    db.execute("SELECT COUNT(*) FROM Soumission").fetchone()[0],
        "uploads_octets": taille,
    }

# ─── ENTRYPOINT ─────────────────────────────────────────────────────────────────
# Depuis la racine du dépôt :  uvicorn src.web.back.main:app --port 8000
#                         ou   python -m src.web.back.main
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
