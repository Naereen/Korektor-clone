# Korektor - Assistant IA de Correction de Copies Manuscrites

<table>
  <tr>
    <td width="60%" valign="middle">
      <p>Korektor est une application Web (Flask) conçue pour aider à la correction de copies d'examen manuscrites en utilisant des modèles de langage (LLM).</p>
      <p><strong>Fonctionnalités :</strong></p>
      <ol>
        <li><strong>Numérisation et Import</strong> : Import direct de scans A4 ou découpage intelligent de scans (A3 -> A4), avec nombre de pages par copie configurable, puis regroupement par étudiant.</li>
        <li><strong>Structuration du Sujet</strong> : Analyse du sujet et du corrigé pour générer un barème structuré (questions, réponses attendues, points).</li>
        <li><strong>Extraction (OCR)</strong> : Transcription du contenu manuscrit en Markdown avec structuration assistée (questions, réponses).</li>
        <li><strong>Correction IA</strong> : Notation assistée générant des notes et des commentaires. La correction considère à la fois le texte et l'image et l'historique des corrections des copies précédentes.</li>
        <li><strong>Vérification Professeur</strong> : Interface (relativement) ergonomique pour relire les copies, ajuster les notes et annoter.</li>
        <li><strong>Gestion des étudiants</strong> : Affichage, recherche, tri et édition du roster CSV associé au projet actif.</li>
        <li><strong>Bilan graphique</strong> : Affichage de plusieurs visualisations de l'évaluation, avec téléchargement individuel ou export global en PNG.</li>
      </ol>
    </td>
    <td width="30%" valign="middle">
      <img src="korektor.jpeg" alt="Korektor" width="100%">
    </td>
  </tr>
</table>

[![CI](https://github.com/Naereen/Korektor-clone/actions/workflows/ci.yml/badge.svg)](https://github.com/Naereen/Korektor-clone/actions/workflows/ci.yml)
[![Maintenance](https://img.shields.io/badge/Maintained%3F-yes-green.svg)](https://GitHub.com/Naereen/Korektor-clone/graphs/commit-activity)
[![GitHub license](https://img.shields.io/github/license/Naereen/Korektor-clone)](https://github.com/Naereen/Korektor-clone/blob/master/LICENSE)

![Maintenu par : Lilian Besson](https://img.shields.io/badge/Maintenu%20par-Lilian%20Besson-yellow)
[![Demandez moi n'importe quoi !](https://img.shields.io/badge/Demandez%20moi-n'%20importe%20quoi-1abc9c.svg)](https://GitHub.com/Naereen/Korektor-clone/issues/new)
[![GitHub commits](https://badgen.net/github/commits/Naereen/Korektor-clone)](https://GitHub.com/Naereen/Korektor-clone/commit/)
[![GitHub latest commit](https://badgen.net/github/last-commit/Naereen/Korektor-clone)](https://GitHub.com/Naereen/Korektor-clone/commit/)
[![GitHub issues](https://img.shields.io/github/issues/Naereen/Korektor-clone.svg)](https://GitHub.com/Naereen/Korektor-clone/issues/)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=flat-square)](http://makeapullrequest.com)
[![Made Openly: Human + AI](https://madeopenly.com/badge.svg?l=human-ai&s=light&z=small&v=robot)](https://madeopenly.com)

[![made-with-python](https://img.shields.io/badge/Made%20with-Python-1f425f.svg)](https://www.python.org/)
[![made-with-flask](https://img.shields.io/badge/Made%20with-Flask-1f425f.svg)](https://flask.palletsprojects.com/)
[![made-with-typst](https://img.shields.io/badge/Made%20with-Typst-1f425f.svg)](https://typst.app/)
[![made-with-javascript](https://img.shields.io/badge/Made%20with-JavaScript-1f425f.svg)](https://www.javascript.com)
[![GitHub](https://badgen.net/badge/icon/github?icon=github&label)](https://github.com)
![Terminal](https://badgen.net/badge/icon/terminal?icon=terminal&label)

## Exemple rapide de deux rapports de synthèse

- Pour commencer, vous pouvez lire [ce rapport de synthèse d'une correction assistée par cet outil, celui à destination du professeur](exemple/exports_pdf/Resume_correcteur.pdf).
- Vous pouvez aussi lire [un des rapports de synthèse individuel, celui à destination d'un étudiant](exemple/exports_pdf/Rapport_court_copie_02.pdf).

## Des captures d'écran

### Import d'un projet et configuration
![](demo-screenshots/demo-1-importe-et-configure.png)

### Vérification ou édition de la liste des étudiants
![](demo-screenshots/demo-2-liste-etudiants.png)

### Vérification du barème
Question QCM :
![](demo-screenshots/demo-3-verif-bareme-qcm.png)

Question ouverte :
![](demo-screenshots/demo-3-verif-bareme-ouverte.png)

### Découpage des copies par étudiant, et anonymisation
![](demo-screenshots/demo-4-decoupage-et-anonymisation.png)

### Extraction du texte des copies (OCR), par appels LLM AI
![](demo-screenshots/demo-5-ocr-extraction.png)

### Vérification de l'extraction OCR
![](demo-screenshots/demo-6-verification-ocr.png)

### Correction automatique des copies, par appels LLM AI
![](demo-screenshots/demo-7-correction-automatique.png)

### Vérification de la correction automatique
![](demo-screenshots/demo-8-verification-correction.png)

### État de la correction et bilans statistiques (avec des graphiques)
![](demo-screenshots/demo-9-etat-correction-1.png)
![](demo-screenshots/demo-9-etat-correction-2.png)
![](demo-screenshots/demo-9-etat-correction-3.png)
![](demo-screenshots/demo-9-etat-correction-4.png)

### Résumé et synthèse de la correction, par appels LLM AI
![](demo-screenshots/demo-10-resume-correcteur-synthese-1.png)
![](demo-screenshots/demo-10-resume-correcteur-synthese-2.png)

### Documentation complète et détaillée (en entier ici)
![](demo-screenshots/demo-11-documentation-1.png)
![](demo-screenshots/demo-11-documentation-2.png)
![](demo-screenshots/demo-11-documentation-3.png)
![](demo-screenshots/demo-11-documentation-4.png)
![](demo-screenshots/demo-11-documentation-5.png)
![](demo-screenshots/demo-11-documentation-6.png)
![](demo-screenshots/demo-11-documentation-7.png)
![](demo-screenshots/demo-11-documentation-8.png)

### Paramètres globaux (choix entre ILAAS et Google Gemini)
![](demo-screenshots/demo-12-parametres.png)

-----

## Installation

1.  **Prérequis** : Python 3.12+, [uv](https://docs.astral.sh/uv/)
    Les dépendances frontend JavaScript/CSS (Bootstrap, CodeMirror, Chart.js, Plotly, marked, DOMPurify, Highlight.js, MathJax, etc.) sont déjà installées localement dans `correct_ai/cdn/` et aucune requête CDN n'est nécessaire au fonctionnement de l'interface.
2.  **Créer l'environnement virtuel et installer les dépendances** :
    ```bash
    uv venv
    source .venv/bin/activate
    uv pip install -r requirements.txt
    ```
3.  **Configurer une clé d'API LLM** correspondant au fournisseur choisi dans Paramètres. ILAAS reste le choix par défaut :

```bash
export ILAAS_API_KEY="votre_cle_ici"
# Pour utiliser Google Gemini à la place :
export GEMINI_API_KEY="votre_cle_ici"
```

## Utilisation

1.  **Lancer l'application** :

```bash
uv run python correct_ai/app.py
```

    L'interface est accessible sur [http://127.0.0.1:5000](http://127.0.0.1:5000).

2.  **Configurer le projet** :
    *   L'application travaille par défaut dans le dossier `./exemple`.
    *   Le dossier de travail se change depuis l'onglet **Import** (champ "Dossier du projet").
    *   Les dossiers validés sont mémorisés dans ce navigateur. Double-cliquez dans le champ ou appuyez sur ↓ pour retrouver les chemins récemment utilisés ; la saisie manuelle et le sélecteur de dossier restent disponibles.
    *   Fichiers requis : `sujet.md`, `corrige.md`, `liste-etudiants.csv`.
    *   Le `bareme.csv` est **généré automatiquement** depuis l'onglet Import (via `subject_analysis.py`). L'onglet **Vérif Barème** permet de contrôler et modifier chaque question, y compris les réponses multilignes, avant la correction. Les changements enregistrés sont aussi reportés dans `korektor.db` si la base existe déjà.
    *   L'onglet **Étudiants** permet de consulter, rechercher, trier, ajouter, modifier et supprimer les étudiants dans `liste-etudiants.csv`. L'identifiant est conservé lors d'une modification car il sert aux associations entre copies et étudiants.

3.  **Procédure** :
    *   **Étudiants** : Gérez la liste des étudiants du projet actif ; nom, prénom et identifiant sont requis, le groupe et l'e-mail sont facultatifs.
    *   **Import** : Définissez le dossier projet, vérifiez la structure des fichiers, générez le barème, importez le PDF scanné et indiquez le nombre de pages A4 constituant une copie. La valeur proposée est 2 pour un PDF déjà en A4 et 4 pour un livret A3.
    *   **Vérif Barème** : Recherchez, filtrez et modifiez les questions, leur type, leurs points et leurs réponses. La date et l'heure de dernière construction du barème sont affichées dans l'en-tête. Ajoutez ou réordonnez des questions, puis enregistrez avant de poursuivre vers Découpage. Une question déjà corrigée ne peut pas être supprimée.
    *   **Découpage** : Choisissez l'import direct A4 ou le découpage A3→A4, puis validez les débuts de copie et l'identification des étudiants. Configurez les marges haute, gauche et droite : les lignes rouges sont déplaçables à la souris, les coins haut-gauche et haut-droit sont hachurés, et les hauteurs/largeurs peuvent être ajustées ou réinitialisées par copie. La barre de réglage reste visible lors du défilement.
    *   **OCR** : Lancez l'extraction OCR sur un lot de copies (bouton Annuler disponible). Les pages PDF envoyées au modèle sont rendues à 150 DPI, limitées à 1 800 pixels sur leur plus grand côté et compressées en JPEG (qualité 85). Sous la barre de progression, le temps écoulé depuis le début de l'appel LLM de la page en cours s'affiche en secondes, puis en minutes et heures si nécessaire ; il se fige à la fin de l'appel et repart à zéro pour la page suivante.
    *   **Vérif OCR** : Relisez et corrigez le texte extrait page par page dans un éditeur CodeMirror Markdown avec numéros de ligne, puis contrôlez le rendu LaTeX dans l'aperçu. La date de reconstruction de l'extraction s'affiche près de l'identité de l'étudiant.
    *   **Correction** : Lancez la correction assistée incrémentale sur un lot de copies. Sous la barre de progression, le temps écoulé de l'appel LLM en cours s'affiche en secondes, puis en minutes et heures si nécessaire ; il se fige à la fin de l'appel et repart à zéro au suivant.
    *   Les consoles des traitements OCR et Correction préfixent chaque ligne par la date et l'heure au format `[AAAA-MM-JJ HH:MM:SS]`.
    *   **Vérif Correction** : Passez en revue chaque copie : réponses étudiant, barème, commentaires, raisonnement LLM et notes. Les commentaires et raisonnements disposent chacun d'un onglet **Markdown** éditable/visible et d'un onglet **Aperçu** rendu en Markdown sécurisé (Aperçu est activé par défaut). La date de correction s'affiche près de l'identité et les flèches passent à la copie précédente ou suivante. Pour chaque question annotée, visualisez l'extrait manuscrit et ses zones d'erreur.
    *   **Bilan** : Dashboard avec l'état global, les statistiques de classe, les notes et les copies problématiques. Les notes peuvent être transformées dynamiquement par $x \mapsto \alpha x^\gamma+\beta$, avec clamp à [0 ; 20], paramètres mémorisés dans le navigateur et assistants pour atteindre un min/max ou une moyenne/max. Les graphiques gardent les échelles propres à chaque question ; un nuage rang/notes affiche la régression linéaire, $R^2$, RMSE et la moyenne. L'export CSV ajoute `Note_transformée_sur_20`.
    *   **Rapports individuels** : Depuis le Bilan, téléchargez un rapport long (`Rapport_long_copie_XX.pdf`) avec énoncés et corrigés, ou un rapport court (`Rapport_court_copie_XX.pdf`) limité aux notes, appréciations, synthèse générale et graphiques. La génération en lot produit les deux versions.
    *   **Résumé correcteur** : Générez une synthèse par question et une synthèse globale. Chaque synthèse dispose d'un onglet **Markdown** éditable et d'un **Aperçu** sécurisé (Aperçu par défaut), d'un bouton de régénération précise et d'un état coloré (réussie, en cours, absent, échec). Le rapport synthétique Typst est enregistré dans `exports_pdf/Resume_correcteur.pdf` ; les synthèses disponibles peuvent être éditées sans nouvel appel LLM.

    Le parcours est accéléré entre les étapes : un import, un découpage ou un traitement batch terminé avec succès ouvre automatiquement l'étape suivante. Les pages de relecture **Vérif OCR** et **Vérif Correction** proposent un bouton explicite de fin qui sauvegarde les modifications avant de continuer. Le **Bilan** fournit enfin un accès direct aux **Rapports**. Une annulation ou une erreur de traitement ne déclenche aucune redirection.

## Structure des Données

### Base de Données SQLite (`korektor.db`)
Le système utilise désormais une base SQLite pour stocker toutes les corrections avec :
*   Table `sujet` : Contenu du sujet
*   Table `corrige` : Corrigé officiel
*   Table `bareme` : Barème avec questions, réponses attendues, points
*   Table `copies` : Métadonnées des copies
*   Table `corrections` : **Toutes les corrections avec `raisonnement_llm`** (note, commentaire, raisonnement détaillé, champs QCM). Les colonnes facultatives `crop_image_path` (chemin du PNG) et `bounding_boxes` (texte JSON) conservent les extraits de questions et leurs zones. Les anciennes bases sont migrées automatiquement à leur ouverture.

Les zones sont enregistrées sous la forme `[{"bbox_2d": [ymin, xmin, ymax, xmax], "label": "Erreur", "page": 2}]`, avec des coordonnées entières de 0 à 1000 relatives à la page. Le champ `page` (numérotation à partir de 1) est requis pour recadrer une copie multipage ; il peut être omis pour une page unique. Les boîtes absentes ou invalides deviennent `[]`. Le premier recadrage exploitable de chaque question est enregistré dans `cropped_questions/` par `correct_ai.image_processing` ; si le PDF est inaccessible ou la page inconnue, les boîtes restent enregistrées sans chemin PNG.

Certaines rubriques ne sont pas encore utilisées, mais la base est un bon point de départ pour vérifier ou affiner les corrections en discutant avec des agents IA.

### Fichiers par copie (ex: `Copie_01`)
Le système conserve aussi :
*   `Copie_01.pdf` : Le scan individuel.
*   `extraction.md` : Le contenu transcrit (vérifiable via l'onglet "Vérification OCR").
*   `page<xx>.md` : Chaque page du scan est sauvegardée séparément pour faciliter la vérification.
*   `raw_page<xx>.md` : Copie brute de la passe OCR 1 conservée avant une éventuelle passe de raffinement.
*   `.korektor_split.json` : Le nombre de pages A4 par copie retenu lors du dernier import du projet. Les anciens projets sans ce fichier utilisent 4 pages par copie.

### Livret PDF individuel (Typst)

Le module `correct_ai.pdf_builder` génère des livrets A4 individuels à partir de la base SQLite. La version longue (`Rapport_long_copie_XX.pdf`) contient les énoncés, corrigés, appréciations, notes, graphiques et recadrages annotés ; la version courte (`Rapport_court_copie_XX.pdf`) conserve les notes, appréciations, graphique et synthèse générale sans énoncé ni corrigé. Une appréciation générale est générée automatiquement par LLM puis mise en cache dans SQLite tant que les données de la copie n'ont pas changé. La dépendance Python `typst` compile directement les rapports.

Chaque génération conserve aussi une source recompilable dans `rapports_typst/copie_XX/` ou `rapports_typst/synthese/` : template `.typ`, JSON de données adjacent (`data_copie_XX.json` ou `data_synthese.json`), graphiques/crops PNG ou SVG et dossier `vendor/`. Ces dossiers peuvent être ouverts et recompilés directement depuis VS Code ou un autre éditeur Typst.

Le livret utilise **TeX Gyre Pagella**, proche de Palatino. Sur Debian/Ubuntu, la police est fournie par le paquet `fonts-texgyre` ; si elle est absente, Typst se replie sur `DejaVu Sans` pour conserver un PDF lisible.

```python
from correct_ai.pdf_builder import generate_student_pdf

generate_student_pdf(
  copie_id=1,
  db_path="exemple/korektor.db",
  output_pdf_path="rapports_pdf/Copie_01.pdf",
)
```

Le chemin de sortie relatif est résolu à partir du dossier du projet. Les fichiers JSON et les images nécessaires à la compilation sont temporaires et supprimés après génération.

## Configuration API

Le fournisseur d'inférence se choisit dans **Paramètres** et ce choix est conservé dans `.correctai_config.json`. Par défaut, Korektor utilise **ILAAS (Qwen)**. **Google Gemini (Flash)** utilise le modèle `gemini-flash-latest` et le SDK officiel `google-genai`.

```bash
export ILAAS_API_KEY="votre_cle_ici"
# Ou, pour Gemini :
export GEMINI_API_KEY="votre_cle_ici"
```

---

## Configuration Recommandée

### Provider par défaut
- **UNISTRA_QWEN** (Qwen3) avec `thinking=True` : Le plus fiable pour la correction.

### Paramètres clés
- **Timeout** : 600 secondes (toutes les requêtes)
- **Thinking** : Activé par défaut (`chat_template_kwargs: {"enable_thinking": true}`)
- **Parsing JSON** : `json_repair` utilisé automatiquement en cas d'erreur.

### Génération du barème
- Utilisez `subject_analysis.py` avec `corrige.md` pour générer un `bareme.csv` fidèle.
- Les marqueurs de question `(--Qx.y)` dans `sujet.md` doivent être placés **après** chaque question.

---

## API REST

### Endpoints de Base de Données (SQLite)
Des nouvelles routes permettent d'accéder directement aux données depuis la base :

```bash
# Récupérer le barème depuis la DB
GET /api/db/bareme

# Lister toutes les copies depuis la DB
GET /api/db/copies

# Récupérer les corrections d'une copie (avec raisonnement_llm et métadonnées des extraits annotés)
GET /api/db/corrections/<copie_id>

# Statistiques de correction
GET /api/bilan/stats

# Afficher ou télécharger le livret Typst d'une copie (PDF inline, mis en cache)
GET /api/copies/1/pdf

# Recompiler le livret après modification d'une correction
GET /api/copies/1/pdf?refresh=1

# Régénérer les livrets de toutes les copies dans exports_pdf/
POST /api/copies/generate-all-pdfs

# Afficher le recadrage manuscrit annoté d'une correction (PNG inline)
GET /api/corrections/1/crop
```

La génération en lot renvoie un JSON avec `generated`, `total` et `errors`. Les ressources absentes donnent une erreur JSON 404 ; une erreur de génération, y compris partielle dans le lot, renvoie un JSON 500 contenant les copies concernées. Les livrets déjà générés sont réutilisés lors d'un GET individuel ; le POST de génération en lot les actualise.
Chaque correction renvoyée par `GET /api/db/corrections/<copie_id>` inclut son `id`, son `crop_image_path` éventuel et `bounding_boxes` sous forme de liste JSON, afin d'afficher l'extrait et ses zones annotées pendant la vérification.

## Commandes CLI

### Générer le barème
```bash
python correct_ai/subject_analysis.py --project-dir mon_projet
```

### Corriger des copies (v2, incrémentale)
```bash
# Toutes les copies
uv run python correct_ai/batch_correction_v2.py --project-dir mon_projet --start 1 --end 31

# Mode test (sans appel LLM)
uv run python correct_ai/batch_correction_v2.py --project-dir mon_projet --start 1 --end 5 --test-mode
```

### Options disponibles
- `--start` / `--end` : Plage de copies (inclusif)
- `--provider` : Provider LLM (`UNISTRA_QWEN` par défaut)
- `--test-mode` : Mode test sans appel LLM réel

### Raffinement optionnel de l'OCR

Après la passe OCR 1, une passe 2 multimodale peut être activée dans **Paramètres** ou depuis l'interface OCR. Elle compare chaque image aux textes de la passe 1, conserve le texte brut dans `raw_pageXX.md`, puis ne remplace `pageXX.md` que si le garde-fou accepte le résultat.

```bash
# Passe 1 Gemma puis passe 2 Qwen via ILaaS
uv run python correct_ai/batch_extraction.py --project-dir mon_projet --start 1 --end 31 \
  --provider ILAAS_OSS_GEMMA --refine-ocr --refine-provider ILAAS_OSS_GEMMA \
  --refine-model qwen-3.6-35b-instruct --refine-mode all
```

Options disponibles :
- `--refine-ocr` : active la passe 2 (désactivée par défaut).
- `--refine-provider` : fournisseur multi-modal ; repli sur le fournisseur OCR si omis.
- `--refine-model` : modèle du raffinement ; repli sur le modèle courant si omis.
- `--refine-mode all|selective` : toutes les pages ou uniquement les pages douteuses.

### Correction Incrémentale (v2)
Le module `batch_correction_v2.py` implémente une approche avancée :

```bash
# Correction incrémentale avec raisonnement détaillé
python correct_ai/batch_correction_v2.py --project-dir exemple2 --start 1 --end 20

# Avec sélection aléatoire de copies précédentes pour contexte
python correct_ai/batch_correction_v2.py --random-context 10
```

**Fonctionnalités** :
- **Raisonnement détaillé** : Chaque correction inclut un champ `raisonnement_llm` expliquant le processus
- **Contexte historique** : Le LLM utilise les corrections des copies précédentes pour uniformiser les notes
- **Sélection aléatoire** : Jusqu'à 10 copies déjà corrigées sont sélectionnées aléatoirement pour le contexte
- **Retry automatique** : En cas d'échec API, retry 2 fois avant de passer à la copie suivante
- **Logging** : Progress logging avec timestamps toutes les 30 secondes

---

## Interface : Vérification OCR

L'onglet **Vérif OCR** permet de vérifier et corriger manuellement l'extraction :

- Visualisation page par page des PDF
- Édition du contenu Markdown extrait avec CodeMirror, coloration Markdown, numéros de ligne et retour automatique à la ligne
- Prévisualisation Markdown avec rendu LaTeX (MathJax) et coloration des blocs de code
- **Bouton Sauvegarder** pour enregistrer la page courante
- **Bouton Annuler** pour revenir à la dernière version sauvegardée
- **Détection d'erreurs LaTeX** (dollars impairs, backslashs non échappés)
- Confirmation avant de quitter une page modifiée
- Reconstruction de `extraction.md` à partir de toutes les pages

---

## :scroll: Licence MIT

[Licence MIT](https://lbesson.mit-license.org/) (fichier [LICENSE](LICENSE) en anglais).
© [Philippe HELLUY](https://irma.math.unistra.fr/~helluy/), 2025/2026 ;
[Lilian BESSON](https://GitHub.com/Naereen), depuis Septembre 2026.
