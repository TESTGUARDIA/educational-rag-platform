"""
GEN-08 : ajustement QLoRA d'un modèle de 7 à 8 milliards de paramètres sur le dataset GEN-07.

Plan, mesure et passage dans Ollama : docs/plan-gen08.md.

    python scripts/entrainer_gen08.py verifier                       # données seules, sans GPU
    pip install -r requirements-gen08.txt                            # sur la machine GPU
    python scripts/entrainer_gen08.py entrainer --base Qwen/Qwen2.5-7B-Instruct
    python scripts/entrainer_gen08.py fusionner sortie_banc/gen08/<lancement>

Données : sft_train.jsonl et sft_val.jsonl écrits par scripts/dataset_gen07.py (consigne de
l'application + texte d'une section → JSON des questions retenues). La perte ne porte que sur
la réponse (le JSON), pas sur la consigne.
"""

import argparse
import datetime
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
DONNEES = RACINE / "sortie_banc" / "dataset_gen07"
SORTIE = RACINE / "sortie_banc" / "gen08"
CHAMPS = {"question", "raisonnement", "reponse", "source", "bloom", "difficulte"}
CARACTERES_PAR_JETON = 3.5          # ordre de grandeur pour du français ; la vraie mesure est faite par le tokenizer
LONGUEUR_MAX = 3072                 # jetons : consigne (~1 400) + section (~500) + réponse (~600 par question)

# Hyperparamètres de départ (QLoRA usuel pour 7-8 B) ; chaque lancement les enregistre
PARAMETRES = {
    "lora_r": 16, "lora_alpha": 32, "lora_dropout": 0.05, "epoques": 2, "taux": 2e-4,
    "lot": 1, "accumulation": 16, "echauffement": 0.03, "longueur_max": LONGUEUR_MAX,
}


def charger(dossier: Path, partie: str) -> list[dict]:
    chemin = dossier / f"sft_{partie}.jsonl"
    if not chemin.exists():
        sys.exit(f"{chemin} introuvable : lancer d'abord scripts/dataset_gen07.py")
    return [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def en_prompt_completion(exemple: dict) -> dict:
    """Format « prompt / completion » de TRL : la perte ne porte que sur la completion."""
    user, assistant = exemple["messages"]
    assert user["role"] == "user" and assistant["role"] == "assistant", "exemple mal formé"
    return {"prompt": [user], "completion": [assistant]}


def verifier(dossier: Path) -> dict:
    """Contrôle des données avant de réserver le GPU : volumes, JSON des réponses, longueurs."""
    bilan = {}
    for partie in ("train", "val", "test"):
        exemples = charger(dossier, partie)
        longueurs, questions, erreurs = [], 0, []
        for i, e in enumerate(exemples):
            try:
                pc = en_prompt_completion(e)
                sortie = json.loads(pc["completion"][0]["content"])["questions"]
                manquants = [CHAMPS - set(q) for q in sortie if CHAMPS - set(q)]
                if not sortie or manquants:
                    raise ValueError(f"champs manquants : {manquants}" if manquants else "aucune question")
                questions += len(sortie)
                longueurs.append(len(pc["prompt"][0]["content"]) + len(pc["completion"][0]["content"]))
            except Exception as err:            # noqa: BLE001 — on liste tout ce qui ne va pas
                erreurs.append(f"{partie} #{i} : {err}")
        jetons = [n / CARACTERES_PAR_JETON for n in longueurs]
        bilan[partie] = {
            "exemples": len(exemples), "questions": questions, "erreurs": erreurs,
            "jetons_median": round(statistics.median(jetons)) if jetons else 0,
            "jetons_max": round(max(jetons)) if jetons else 0,
            "trop_longs": sum(j > LONGUEUR_MAX for j in jetons),
        }
    for partie, b in bilan.items():
        print(f"{partie:5} : {b['exemples']} exemples, {b['questions']} questions, ~{b['jetons_median']} jetons "
              f"(max ~{b['jetons_max']}, {b['trop_longs']} au-delà de {LONGUEUR_MAX}), {len(b['erreurs'])} erreurs")
        for e in b["erreurs"][:5]:
            print("   ", e)
    return bilan


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=RACINE, check=True).stdout.strip()
    except Exception:                           # noqa: BLE001
        return "?"


def entrainer(dossier: Path, base: str, sortie: Path, p: dict) -> Path:
    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    if not torch.cuda.is_available():
        sys.exit("Pas de GPU CUDA : QLoRA (bitsandbytes 4 bits) demande une carte NVIDIA.")
    bf16 = torch.cuda.is_bf16_supported()       # Ampere et plus ; sinon fp16 (Turing : RTX 20xx)
    calcul = torch.bfloat16 if bf16 else torch.float16
    train = [en_prompt_completion(e) for e in charger(dossier, "train")]
    val = [en_prompt_completion(e) for e in charger(dossier, "val")]

    lancement = sortie / f"{datetime.datetime.now():%Y-%m-%d_%H%M}_{base.split('/')[-1]}"
    lancement.mkdir(parents=True, exist_ok=True)
    meta = {"base": base, "parametres": p, "commit": _commit(), "gpu": torch.cuda.get_device_name(0),
            "precision": "bf16" if bf16 else "fp16", "exemples": {"train": len(train), "val": len(val)}}
    (lancement / "lancement.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    tokenizer = AutoTokenizer.from_pretrained(base)
    modele = AutoModelForCausalLM.from_pretrained(
        base, device_map="auto", torch_dtype=calcul,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                               bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=calcul))
    config = SFTConfig(
        output_dir=str(lancement / "points"), num_train_epochs=p["epoques"], learning_rate=p["taux"],
        per_device_train_batch_size=p["lot"], gradient_accumulation_steps=p["accumulation"],
        lr_scheduler_type="cosine", warmup_ratio=p["echauffement"], max_length=p["longueur_max"],
        completion_only_loss=True, gradient_checkpointing=True, bf16=bf16, fp16=not bf16,
        eval_strategy="steps", eval_steps=50, save_steps=50, save_total_limit=2, logging_steps=10,
        load_best_model_at_end=True, metric_for_best_model="eval_loss", report_to="none", seed=0)
    trainer = SFTTrainer(
        model=modele, args=config, processing_class=tokenizer,
        train_dataset=Dataset.from_list(train), eval_dataset=Dataset.from_list(val),
        peft_config=LoraConfig(r=p["lora_r"], lora_alpha=p["lora_alpha"], lora_dropout=p["lora_dropout"],
                               target_modules="all-linear", task_type="CAUSAL_LM"))
    debut = time.monotonic()
    trainer.train()
    trainer.save_model(str(lancement / "adaptateur"))
    tokenizer.save_pretrained(str(lancement / "adaptateur"))
    meta.update(duree_h=round((time.monotonic() - debut) / 3600, 2),
                historique=trainer.state.log_history, meilleure_val=trainer.state.best_metric)
    (lancement / "lancement.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Adaptateur LoRA : {lancement / 'adaptateur'} ({meta['duree_h']} h)")
    return lancement


def fusionner(lancement: Path) -> Path:
    """Adaptateur + modèle de base → modèle complet, à convertir en GGUF pour Ollama."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    base = json.loads((lancement / "lancement.json").read_text(encoding="utf-8"))["base"]
    modele = AutoModelForCausalLM.from_pretrained(base, torch_dtype=torch.float16, device_map="cpu")
    modele = PeftModel.from_pretrained(modele, str(lancement / "adaptateur")).merge_and_unload()
    cible = lancement / "fusionne"
    modele.save_pretrained(str(cible), safe_serialization=True)
    AutoTokenizer.from_pretrained(str(lancement / "adaptateur")).save_pretrained(str(cible))
    print(f"Modèle complet : {cible}\nSuite : conversion GGUF et Ollama, voir docs/plan-gen08.md")
    return cible


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sous = ap.add_subparsers(dest="action", required=True)
    v = sous.add_parser("verifier", help="contrôler les données (sans GPU)")
    v.add_argument("--donnees", type=Path, default=DONNEES)
    e = sous.add_parser("entrainer", help="ajustement QLoRA (GPU NVIDIA)")
    e.add_argument("--donnees", type=Path, default=DONNEES)
    e.add_argument("--base", default="Qwen/Qwen2.5-7B-Instruct", help="modèle Hugging Face de 7 à 8 B")
    e.add_argument("--sortie", type=Path, default=SORTIE)
    for cle, val in PARAMETRES.items():
        e.add_argument(f"--{cle.replace('_', '-')}", type=type(val), default=val)
    f = sous.add_parser("fusionner", help="adaptateur + modèle de base → modèle complet")
    f.add_argument("lancement", type=Path)
    a = ap.parse_args(argv)
    if a.action == "verifier":
        bilan = verifier(a.donnees)
        sys.exit(1 if any(b["erreurs"] for b in bilan.values()) else 0)
    if a.action == "entrainer":
        entrainer(a.donnees, a.base, a.sortie, {k: getattr(a, k) for k in PARAMETRES})
    else:
        fusionner(a.lancement)


if __name__ == "__main__":
    main()
