# État de l'art — pôle Génération

Mise à jour : 8 décembre 2026 (revue du 12 novembre 2026). Remplace, pour la génération, la
partie correspondante de l'état de l'art d'octobre (v5).

Périmètre : génération de questions de cours, génération de problèmes de mathématiques,
évaluation de leur qualité, et lecture des cours en PDF. Toutes les références ci-dessous
ont été vérifiées (arXiv, Crossref, ACL Anthology, CVF) le 8 décembre 2026.

La colonne « Dans TestGuardAI » dit ce que nous en reprenons, et où. « À faire » signifie
que l'idée n'est pas encore dans le code.

## 1. Génération de questions de cours

| Référence | Ce qu'on en retient | Dans TestGuardAI |
|---|---|---|
| Oliveira *et al.* (2026). *Automatic Question Generation with Large Language Models: A Survey.* ACM Computing Surveys. [doi:10.1145/3832773](https://doi.org/10.1145/3832773) | Panorama récent de la génération automatique de questions par LLM : méthodes, critères et protocoles d'évaluation. | Cadre général de GEN-01 à GEN-05. |
| Elkins *et al.* (2024). *How Teachers Can Use Large Language Models and Bloom's Taxonomy to Create Educational Quizzes.* [arXiv:2401.05914](https://arxiv.org/abs/2401.05914) | Des questions générées en visant un niveau de Bloom, jugées par des enseignants. | GEN-05 : niveau de Bloom imposé pour chaque question. |
| Scaria *et al.* (2024). *Automated Educational Question Generation at Different Bloom's Skill Levels using Large Language Models: Strategies and Evaluation.* [arXiv:2408.04394](https://arxiv.org/abs/2408.04394) — code : [AEQG_Blooms_Evaluation_LLMs](https://github.com/nicyscaria/AEQG_Blooms_Evaluation_LLMs) | Les modèles réussissent moins bien les niveaux élevés de Bloom ; la consigne donnée au modèle compte beaucoup. Évaluation par experts et par LLM. | GEN-05 : consigne par niveau, plus une règle sur le verbe de la question comme repli et contrôle. Accord avec un enseignant à mesurer (`scripts/accord_gen05.py`). |
| Wang *et al.* (2026). *From Memorization to Creation: Evaluating the Cognitive Depth of LLM-Generated Educational Questions.* [arXiv:2606.18257](https://arxiv.org/abs/2606.18257) | Mesure de la profondeur cognitive des questions générées par LLM. | GEN-05 : répartition des niveaux contrôlée dans le rapport de génération. |
| Yu *et al.* (2025). *From Recall to Reasoning: Automated Question Generation for Deeper Math Learning through Large Language Models.* [arXiv:2505.11899](https://arxiv.org/abs/2505.11899) | Génération de questions de maths qui demandent du raisonnement, pas seulement du rappel. | GEN-05 / GEN-07 : questions de raisonnement en maths. |
| Maity *et al.* (2025). *Can large language models meet the challenge of generating school-level questions?* Computers and Education: Artificial Intelligence. [doi:10.1016/j.caeai.2025.100370](https://doi.org/10.1016/j.caeai.2025.100370) | Questions de niveau scolaire générées par LLM. | Cible lycée de TestGuardAI. |
| Lan *et al.* (2024). *Survey of Natural Language Processing for Education: Taxonomy, Systematic Review, and Future Trends.* [arXiv:2401.07518](https://arxiv.org/abs/2401.07518) | Panorama du TAL pour l'éducation, dont la génération de questions. | Contexte général. |

## 2. Génération de problèmes de mathématiques

| Référence | Ce qu'on en retient | Dans TestGuardAI |
|---|---|---|
| Tang *et al.* (2024). *MathScale: Scaling Instruction Tuning for Mathematical Reasoning.* [arXiv:2403.02884](https://arxiv.org/abs/2403.02884) | Extraire sujets et points de connaissance, les relier en graphe, puis **composer plusieurs notions** en un problème. | À faire (J3) : notions reliées et composées, banque d'exercices modèles avec le pôle Données. |
| Zhao *et al.* (2025). *PromptCoT: Synthesizing Olympiad-level Problems for Mathematical Reasoning in Large Language Models.* Findings of ACL 2025. [doi:10.18653/v1/2025.findings-acl.935](https://doi.org/10.18653/v1/2025.findings-acl.935) | Notions, puis **raisonnement de conception**, puis problème. | Prototype de problèmes : étape « plan » avant la rédaction. |
| Manem *et al.* (2025). *SAND-Math: Using LLMs to Generate Novel, Difficult and Useful Mathematics Questions and Answers.* [arXiv:2507.20527](https://arxiv.org/abs/2507.20527) | **Générer, puis filtrer.** | GEN-01 / GEN-02 : chaque question est contrôlée (source citée, doublons) ; taux de rejet mesuré pour GEN-07. |
| Hu *et al.* (2025). *QueST: Incentivizing LLMs to Generate Difficult Problems.* [arXiv:2510.17715](https://arxiv.org/abs/2510.17715) | Difficulté estimée par le **taux de réussite d'un modèle « élève »**. | À faire : la difficulté est aujourd'hui déclarée par le modèle (GEN-05), pas mesurée. |
| Peng *et al.* (2026). *CoDiQ: Test-Time Scaling for Controllable Difficult Question Generation.* [arXiv:2602.01660](https://arxiv.org/abs/2602.01660) | Contrôle fin de la difficulté au moment de la génération. | GEN-07 : difficulté visée transmise au générateur ; mesure réelle à faire. |
| Fu *et al.* (2026). *Automatically Generating Hard Math Problems from Hypothesis-Driven Error Analysis.* [arXiv:2604.04386](https://arxiv.org/abs/2604.04386) | Problèmes difficiles construits à partir des erreurs observées des modèles. | Piste pour plus tard. |
| Sekar *et al.* (2025). *Investigations on using Evidence-Based GraphRag Pipeline using LLM Tailored for USMLE Style Questions.* medRxiv. [doi:10.1101/2025.05.03.25325604](https://doi.org/10.1101/2025.05.03.25325604) | Génération de questions d'examen appuyée sur un graphe de connaissances et des preuves. | Piste pour relier les notions du cours (avec MathScale). |

**Vérification des réponses.** La pratique courante est de résoudre le problème plusieurs
fois de façon indépendante, puis de voter. Le prototype vérifie numériquement le corrigé
avec SymPy, ce qui est plus strict, mais avec une seule résolution. À faire : 3 à 5
résolutions avec vote.

## 3. Évaluation de la qualité

| Référence | Ce qu'on en retient | Dans TestGuardAI |
|---|---|---|
| Xu *et al.* (2026). *LLM-as-Judge in Education: A Curriculum-Grounded Marking Pipeline.* [arXiv:2606.17507](https://arxiv.org/abs/2606.17507) | Un modèle juge avec une **grille alignée sur le programme officiel**. | À faire (J3) : un juge distinct du générateur, avec une grille du programme de Terminale. Un modèle juge mal son propre travail. |

L'évaluation par de vrais enseignants reste la référence. Pour GEN-05, 50 questions seront
annotées par un enseignant (accord visé ≥ 70 %).

## 4. Lecture des cours en PDF

| Référence | Ce qu'on en retient | Dans TestGuardAI |
|---|---|---|
| Ouyang *et al.* (2025). *OmniDocBench: Benchmarking Diverse PDF Document Parsing with Comprehensive Annotations.* CVPR 2025. [CVF Open Access](https://openaccess.thecvf.com/content/CVPR2025/html/Ouyang_OmniDocBench_Benchmarking_Diverse_PDF_Document_Parsing_with_Comprehensive_Annotations_CVPR_2025_paper.html) | Jeu de référence pour l'extraction de PDF, formules comprises. Outils évalués : Marker, MinerU, Docling… | ING-01 à ING-03 : extraction par la couche texte (PyMuPDF), titres et listes conservés. Comparaison avec MinerU ou Marker à faire. |
| *TexOCR: Advancing Document OCR Models for Compilable Page-to-LaTeX Reconstruction.* ACL 2026. [aclanthology.org/2026.acl-long.1658](https://aclanthology.org/2026.acl-long.1658/) | Reconstruction des pages scientifiques en LaTeX compilable ; les outils généralistes s'en sortent mal sur ces pages. | Limite connue : les formules des PDF issus de Word sortent mal. ING-04 : OCR Tesseract des pages numérisées (texte seulement, pas les formules). |

## 5. Format de sortie

| Référence | Ce qu'on en retient | Dans TestGuardAI |
|---|---|---|
| Tam *et al.* (2024). *Let Me Speak Freely? A Study on the Impact of Format Restrictions on Performance of Large Language Models.* [arXiv:2408.02442](https://arxiv.org/abs/2408.02442) | Imposer un format strict pendant le raisonnement peut **dégrader** ce raisonnement. | Compromis assumé : GEN-01 exige un JSON valide, donc le schéma est imposé. Le champ `raisonnement` vient avant la réponse. À tester sur le modèle cible : raisonner librement, puis mettre en forme dans un second appel. |

## 6. Écarts restants, par priorité

1. **Mesurer avant d'améliorer** : un jeu de référence (3 chapitres) et une grille de
   notation enseignant (exactitude, conformité au programme, intérêt, difficulté).
2. **Juge distinct** du générateur, avec la grille du programme (Xu *et al.*, 2026).
3. **Banque d'exercices modèles** et composition de notions (MathScale, PromptCoT).
4. **Difficulté mesurée** par le taux de réussite de résolutions indépendantes (QueST, CoDiQ).
5. **Formules** : comparer la vision et MinerU ou Marker sur OmniDocBench ou nos cours.
6. **GEN-08 (LoRA)** : n'entraîner que si le jeu de référence montre un gain face à un
   modèle plus gros bien guidé.
