"""GEN-08 : contrôle des données d'entraînement (scripts/entrainer_gen08.py), sans GPU."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import entrainer_gen08 as e8  # noqa: E402

QUESTION = {"question": "Q ?", "raisonnement": "", "reponse": "R", "source": "S s s s",
            "bloom": "comprendre", "difficulte": "moyen"}


def _exemple(questions):
    return {"messages": [{"role": "user", "content": "Consigne… Texte : section"},
                         {"role": "assistant", "content": json.dumps({"questions": questions})}]}


def _ecrire(dossier, parties):
    for partie, exemples in parties.items():
        (dossier / f"sft_{partie}.jsonl").write_text(
            "".join(json.dumps(x) + "\n" for x in exemples), encoding="utf-8")


def test_format_prompt_completion():
    pc = e8.en_prompt_completion(_exemple([QUESTION]))
    assert pc["prompt"][0]["role"] == "user" and pc["completion"][0]["role"] == "assistant"


def test_verifier_donnees_correctes(tmp_path):
    _ecrire(tmp_path, {"train": [_exemple([QUESTION, QUESTION])], "val": [_exemple([QUESTION])], "test": []})
    bilan = e8.verifier(tmp_path)
    assert (bilan["train"]["exemples"], bilan["train"]["questions"]) == (1, 2)
    assert not any(b["erreurs"] for b in bilan.values())


def test_verifier_signale_les_exemples_mal_formes(tmp_path):
    incomplet = {k: v for k, v in QUESTION.items() if k != "source"}
    casse = {"messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "pas du json"}]}
    _ecrire(tmp_path, {"train": [_exemple([incomplet]), casse, _exemple([])], "val": [], "test": []})
    erreurs = e8.verifier(tmp_path)["train"]["erreurs"]
    assert len(erreurs) == 3 and "source" in erreurs[0]


def test_donnees_absentes(tmp_path):
    with pytest.raises(SystemExit, match="dataset_gen07"):
        e8.verifier(tmp_path)
