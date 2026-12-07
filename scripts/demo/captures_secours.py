"""
Captures de secours de la démo : photographie les écrans clés de la plateforme qui tourne
(vrais modèles, vraies données), pour les montrer si la démo en direct échoue le 10/12.

    pip install playwright && python -m playwright install chromium
    DEMO_PASSWORD=... python scripts/demo/captures_secours.py
    DEMO_PASSWORD=... python scripts/demo/captures_secours.py --url http://localhost --sortie captures_1012

Prérequis : plateforme lancée (docker compose up) avec DEMO_SEED=1, scénarios chargés
(scénario 1 : scripts/demo/charger_scenario1.py). Le script ne modifie rien : il se connecte
en enseignant et en étudiant, ouvre les pages et prend une capture de chacune.
Il reconnaît l'interface servie (HTML/JS actuelle ou React) ; les captures sont datées.
"""

import argparse
import asyncio
import datetime
import os
from pathlib import Path

from playwright.async_api import async_playwright

ENSEIGNANT = "marie.dupont@testguard.ai"
ETUDIANT = "lucas.moreau@testguard.ai"
TITRE_S1 = "Scenario 1"


# Sélecteurs des deux interfaces : HTML/JS actuelle (« vanilla ») et React (src/web/react)
SEL = {
    "vanilla": {"valider": "#lbtn", "connecte": "#app", "copies": "button.ni:has-text('Copies rendues')",
                "lignes": "#subtable tr", "fenetre": "#m-copie", "resultats": "button.ni:has-text('Mes résultats')"},
    "react": {"valider": "form button[type=submit]", "connecte": "#nav-principale",
              "copies": "#nav-principale >> text=Copies", "lignes": "tbody tr",
              "fenetre": "[role=dialog]", "resultats": "#nav-principale >> text=Résultats"},
}


async def interface(page):
    """Quelle interface est servie : React n'a pas de bouton #lbtn."""
    return "vanilla" if await page.locator("#lbtn").count() else "react"


async def connexion(page, url, email, mdp):
    await page.goto(url + "/")
    await page.wait_for_selector("#linput")
    s = SEL[await interface(page)]
    await page.fill("#linput", email)
    await page.fill("#pinput", mdp)
    await page.click(s["valider"])
    await page.wait_for_selector(s["connecte"], state="attached")
    await page.wait_for_timeout(800)
    return s


async def principal(url, mdp, sortie: Path):
    sortie.mkdir(parents=True, exist_ok=True)
    horo = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    faites = []

    async def capture(page, nom, plein=True):
        chemin = sortie / f"{len(faites) + 1:02d}_{nom}.png"
        await page.screenshot(path=str(chemin), full_page=plein)
        faites.append(chemin.name)
        print(f"[ok]  {chemin.name}")

    async with async_playwright() as p:
        nav = await p.chromium.launch()
        ctx = await nav.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = await ctx.new_page()

        await page.goto(url + "/")
        await page.wait_for_selector("#linput")
        await capture(page, "connexion", plein=False)

        # Enseignant : dépôt de cours / génération (scénario 5), copies (scénarios 1 et 2)
        s = await connexion(page, url, ENSEIGNANT, mdp)
        await capture(page, "enseignant_cours_et_generation")
        await page.click(s["copies"])
        await page.wait_for_selector(s["lignes"])
        await page.wait_for_timeout(800)
        await capture(page, "enseignant_copies")

        # Scénario 1 : la copie 30 (Student 30), avec ses phrases surlignées
        for etudiant, nom in (("Student 30", "scenario1_copie30_detail"),
                              ("Student 01", "scenario1_copie01_humaine")):
            ligne = page.locator(s["lignes"], has_text=etudiant)
            if not await ligne.count():
                break
            await ligne.first.locator("button:has-text('Voir')").click()
            await page.wait_for_selector(s["fenetre"], state="visible")
            await page.wait_for_timeout(600)
            await capture(page, nom, plein=False)
            await page.locator(s["fenetre"]).locator("button:has-text('Fermer')").last.click()
            await page.wait_for_timeout(300)
        if not await page.locator(s["lignes"], has_text="Student 30").count():
            print("[!]   scénario 1 absent : lancer d'abord scripts/demo/charger_scenario1.py")

        # « Résultats finaux » (interface HTML/JS) n'est pas capturé : la page affiche encore des
        # données d'exemple écrites dans le HTML, pas les données de la base.

        # Étudiant : ses évaluations et ses résultats (jamais les réponses attendues)
        etu = await ctx.new_page()
        await ctx.clear_cookies()
        s = await connexion(etu, url, ETUDIANT, mdp)
        await capture(etu, "etudiant_evaluations")
        await etu.click(s["resultats"])
        await etu.wait_for_timeout(800)
        await capture(etu, "etudiant_resultats")
        await nav.close()

    (sortie / "LISEZMOI.txt").write_text(
        f"Captures de secours TestGuard AI — prises le {horo} sur {url}\n"
        "Vraies données et vrais modèles de la machine de démo, sans retouche.\n\n"
        + "\n".join(faites) + "\n", encoding="utf-8")
    print(f"{len(faites)} captures dans {sortie}/")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--url", default="http://localhost")
    a.add_argument("--sortie", default="captures_secours_" + datetime.date.today().strftime("%Y%m%d"))
    args = a.parse_args()
    mdp = os.environ.get("DEMO_PASSWORD")
    if not mdp:
        raise SystemExit("Définir DEMO_PASSWORD (le mot de passe des comptes de démonstration).")
    asyncio.run(principal(args.url.rstrip("/"), mdp, Path(args.sortie)))
