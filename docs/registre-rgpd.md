# Registre des traitements RGPD — TestGuardAI

30 novembre 2026 · Éloïse Guimbellot

## Objet du registre

Ce registre liste les 6 traitements de données personnelles du projet TestGuardAI. Il
constitue le critère d'acceptation d'ENF-02 (« registre des traitements rédigé ») du cahier
des charges v2, signé le 13 novembre 2026.

| Élément | Valeur |
|---|---|
| Projet | TestGuardAI, projet G1G2, École Centrale de Lille |
| Client | Laboratoire CRIStAL (Université de Lille), représenté par Slim Hammadi |
| Pilote du registre | Éloïse Guimbellot, cheffe de projet |
| Référente sécurité des données | Virna Martínez, pôle Cybersécurité |
| Contact pour exercer ses droits | contact : cheffe de projet (voir l'équipe) |
| Fin du projet et suppression des données | février 2027 |

Le registre est mis à jour à chaque nouveau traitement : avant toute nouvelle collecte,
ajouter une fiche.

## Les traitements

Deux traitements portent sur des copies d'élèves (T2, T3) : ce sont les plus sensibles, et
les textes y sont anonymisés avant tout stockage.

| N° | Traitement | Personnes concernées | Données | Conservation |
|---|---|---|---|---|
| T1 | Comptes de la plateforme | Enseignants, élèves, administrateurs | Nom, e-mail, rôle, mot de passe haché | Durée du projet |
| T2 | Copies rendues sur la plateforme | Élèves | Réponses anonymisées, notes, scores de détection | 1 an après l'évaluation (ENF-13, purge prévue en J5), au plus tard fin du projet |
| T3 | Corpus de copies pour l'entraînement | Élèves d'avant le 30/11/2022 | Textes anonymisés, matière, niveau, date | Fin du projet |
| T4 | Questionnaire enseignants | Enseignants | Réponses anonymes sur le temps passé et l'IA | Fin du projet |
| T5 | Formulaire de contact | Enseignants volontaires | E-mail, matière, niveau, copies disponibles | Fin du projet, ou plus tôt sur demande |
| T6 | Jeux publics de détection | Auteurs de textes publiés (mémoires DUMAS, thèses…) | Textes publiés et leur source | Fin du projet |

## Fiches des traitements

### T1 · Comptes de la plateforme

- **Finalité** : se connecter et accéder aux fonctions de son rôle (WEB-02).
- **Base légale** : mission pédagogique de l'établissement (à confirmer, voir Points à valider).
- **Données** : nom, e-mail, rôle, mot de passe haché en bcrypt. Aucun mot de passe en clair.
- **Accès** : l'administrateur de la plateforme ; chaque utilisateur pour son propre compte.
- **Hébergement** : base SQLite sur la machine de l'établissement (Docker Compose). Aucun
  service externe.
- **Conservation** : durée du projet, puis suppression de la base.

### T2 · Copies rendues sur la plateforme

- **Finalité** : proposer une note et signaler un usage probable de l'IA. L'enseignant décide
  toujours ; aucune sanction automatique.
- **Base légale** : mission pédagogique de l'établissement (à confirmer).
- **Données** : réponses des élèves, **anonymisées avant stockage** (noms, e-mails, numéros
  remplacés, ENF-02), note proposée, note finale, score de détection.
- **Accès** : l'enseignant du devoir, l'élève pour ses propres résultats, l'administrateur.
- **Hébergement** : machine de l'établissement. Les modèles tournent en local : aucune copie
  n'est envoyée à un service d'IA externe (ENF-01).
- **Conservation** : 1 an après l'évaluation, puis purge automatique (ENF-13, prévue en J5,
  pas encore en place) ; suppression sur demande sous 30 jours.

### T3 · Corpus de copies pour l'entraînement

- **Finalité** : entraîner et mesurer la détection en français (DET-02, DET-04).
- **Base légale** : accord de l'enseignant qui fournit les copies, et finalité de recherche
  (à confirmer).
- **Source** : copies fournies par Slim Hammadi et par des enseignants volontaires, rédigées
  avant le 30/11/2022.
- **Données** : texte anonymisé dès réception, matière, niveau, date. Aucun nom d'élève
  conservé.
- **Accès** : pôles Données et Évaluation.
- **Hébergement** : espace partagé du projet, **jamais dans Git** (§8 du CDC). Les originaux
  non anonymisés sont supprimés après anonymisation.
- **Conservation** : fin du projet (février 2027), puis suppression.

### T4 · Questionnaire enseignants

- **Finalité** : mesurer le temps consacré aux évaluations et la perception de la triche par IA.
- **Base légale** : participation volontaire.
- **Données** : réponses **anonymes** ; ni nom ni e-mail demandés, collecte automatique des
  adresses désactivée.
- **Accès** : l'équipe et ses encadrants.
- **Hébergement** : Google Forms et Google Sheets.
- **Conservation** : fin du projet, puis suppression du formulaire et du Sheet.

### T5 · Formulaire de contact

- **Finalité** : recontacter les enseignants volontaires pour tester le prototype ou partager
  des copies.
- **Base légale** : consentement (formulaire facultatif, séparé du questionnaire).
- **Données** : e-mail, matière, niveau, informations sur les copies disponibles.
- **Accès** : l'équipe seulement ; Sheet « contacts enseignants (confidentiel) » partagé sans
  lien public.
- **Hébergement** : Google Forms et Google Sheets.
- **Conservation** : fin du projet, ou plus tôt sur demande.

### T6 · Jeux publics de détection

- **Finalité** : entraîner et mesurer la détection (jeux de données 6, 7 et 9).
- **Base légale** : réutilisation de textes déjà publiés, dans le respect de la licence de
  chaque source (à vérifier, en particulier celle de DUMAS).
- **Données** : textes de mémoires et de thèses, écrits par des personnes identifiables, et
  leur source.
- **Accès** : pôles Données et Évaluation.
- **Hébergement** : espace partagé du projet, **jamais dans Git** (§8 du CDC).
- **Conservation** : fin du projet, puis suppression.

## Sécurité et droits des personnes

La mesure principale est le traitement 100 % local : aucun cours ni aucune copie ne quitte la
machine de l'établissement.

### Mesures de sécurité

- Modèles d'IA exécutés en local (Ollama, modèles téléchargés) ; aucun appel à une API d'IA
  externe (ENF-01).
- Anonymisation des copies avant stockage : noms reconnus par spaCy, liste des noms de la
  classe, e-mails et numéros remplacés (ENF-02).
- Mots de passe hachés en bcrypt ; jeton d'accès de 15 minutes ; CORS restreint (ENF-03).
- Aucun secret, base de données, copie ni poids de modèle dans Git ; gitleaks signale tout
  secret dans l'intégration continue, et la protection des branches `main` et `develop`, qui
  bloquera la fusion, est en cours d'activation.
- Accès par rôle : un élève ne voit que ses résultats (WEB-02). La restriction de chaque
  enseignant à ses propres devoirs est en cours de correction (décembre 2026) : aujourd'hui,
  un enseignant peut voir les copies de tous les devoirs.
- Sheets des formulaires partagés uniquement avec l'équipe, sans lien public.

### Droits des personnes

| Droit | Comment l'exercer | Délai |
|---|---|---|
| Accès et rectification | E-mail au contact du projet | 30 jours |
| Suppression | E-mail au contact du projet ; l'administrateur supprime le compte et toutes ses données (route d'administration, J2-01) | 30 jours (ENF-13) |
| Opposition | Questionnaire et formulaire de contact facultatifs ; un enseignant peut retirer ses copies du corpus | 30 jours |

Les réponses au questionnaire (T4) sont anonymes : elles ne peuvent pas être retrouvées par
personne, donc pas supprimées une par une.

## Points à valider

- [ ] Faire relire ce registre par la personne chargée de la protection des données de
  Centrale Lille (contact à demander à Slim ou à la pilote), **avant de recevoir les copies
  de T3**.
- [ ] Confirmer le responsable de traitement : l'équipe, l'École Centrale de Lille ou CRIStAL.
- [ ] Confirmer les bases légales de T1, T2 et T3.
- [ ] Choisir l'espace de stockage du corpus T3 (espace partagé de l'école ou du laboratoire)
  et noter qui y a accès.
- [ ] Vérifier que l'adresse de contact de la cheffe de projet figure aussi dans la
  description du formulaire de contact.
- [ ] T4 et T5 : Google peut héberger les données hors de l'Union européenne ; vérifier que
  c'est acceptable, sinon passer sur l'outil de formulaires de l'école.
- [ ] Prévoir à la fin du projet la suppression de toutes les données (base, corpus, Sheets,
  formulaires) et la noter ici avec sa date.
- [ ] Vérifier la licence de DUMAS et des autres jeux publics (T6) avant l'entraînement.
- [ ] Corriger le code pour que chaque enseignant ne voie que ses devoirs, puis mettre à jour
  la mesure de sécurité correspondante.
