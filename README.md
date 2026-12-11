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
    *   **Découpage** : Choisissez l'import direct A4 ou le découpage A3→A4, puis validez les débuts de copie et l'identification des étudiants. Le nombre de pages choisi à l'import détermine les aperçus et les PDF individuels générés.
    *   **OCR** : Lancez l'extraction OCR sur un lot de copies (bouton Annuler disponible). Les pages PDF envoyées au modèle sont rendues à 150 DPI, limitées à 1 800 pixels sur leur plus grand côté et compressées en JPEG (qualité 85). Sous la barre de progression, le temps écoulé depuis le début de l'appel LLM de la page en cours s'affiche en secondes, puis en minutes et heures si nécessaire ; il se fige à la fin de l'appel et repart à zéro pour la page suivante.
    *   **Vérif OCR** : Relisez et corrigez le texte extrait page par page dans un éditeur CodeMirror Markdown avec numéros de ligne, puis contrôlez le rendu LaTeX dans l'aperçu. La date de reconstruction de l'extraction s'affiche près de l'identité de l'étudiant.
    *   **Correction** : Lancez la correction assistée incrémentale sur un lot de copies. Sous la barre de progression, le temps écoulé de l'appel LLM en cours s'affiche en secondes, puis en minutes et heures si nécessaire ; il se fige à la fin de l'appel et repart à zéro au suivant.
    *   Les consoles des traitements OCR et Correction préfixent chaque ligne par la date et l'heure au format `[AAAA-MM-JJ HH:MM:SS]`.
    *   **Vérif Correction** : Passez en revue chaque copie : réponses étudiant, barème, commentaires, raisonnement LLM et notes. La date de correction s'affiche près de l'identité et les flèches du sélecteur passent à la copie précédente ou suivante. Pour chaque question disposant de zones annotées, visualisez l'extrait manuscrit et la liste des erreurs ; le bouton **Générer & Voir le PDF Élève** enregistre les modifications en attente et ouvre un livret à jour dans un nouvel onglet.
    *   **Bilan** : Dashboard avec l'état global, les statistiques de classe, les notes et les copies problématiques. La page affiche la distribution des notes sur 20, la difficulté des questions, le profil moyen de la classe, la dispersion par question et les résultats détaillés d'un étudiant ou de la moyenne de la classe. Les graphiques s'exportent dans `graphiques_notes/`. Le bouton **Générer tous les PDF Élèves (Typst)** crée les livrets dans `exports_pdf/` et la colonne **PDF élève** permet de télécharger une version à jour pour chaque copie.
    *   **Résumé correcteur** : Générez une synthèse des commentaires LLM pour chaque question et une appréciation globale fondée sur ces synthèses et les notes finales des copies entièrement notées. Les énoncés et les appréciations résumées sont rendus en Markdown dans la page et dans le rapport PDF. La liste indique le minimum, la moyenne et le maximum des notes disponibles par question, y compris celles des copies incomplètes. Les commentaires et les notes anonymisées sont transmis au fournisseur LLM configuré. Les résultats sont enregistrés dans la base du projet et signalés comme périmés lorsque les données changent ; **Tout régénérer** permet de les renouveler. Le bouton **Rapport PDF** télécharge un rapport Typst et l'enregistre dans `exports_pdf/Resume_correcteur.pdf`, sans nouvel appel au LLM ; les synthèses absentes ou périmées y sont signalées. Le panneau **Journaux du résumé correcteur** affiche en bas de page les opérations LLM, PDF et les erreurs avec leurs détails techniques. Les événements sont conservés dans `logs/resume_correcteur.log` du projet actif et peuvent être effacés depuis l'interface.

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
*   `.korektor_split.json` : Le nombre de pages A4 par copie retenu lors du dernier import du projet. Les anciens projets sans ce fichier utilisent 4 pages par copie.

### Livret PDF individuel (Typst)

Le module `correct_ai.pdf_builder` génère un livret A4 par copie à partir de la base SQLite. Il affiche les notes validées par le professeur en priorité, la moyenne des copies notées, le corrigé par question et, si disponible, le recadrage annoté du scan. Les réponses et appréciations Unicode sont intégrées comme texte, sans être interprétées comme du code Typst. La dépendance Python `typst` compile le rapport directement : aucun exécutable Typst séparé n'est requis.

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

## :scroll: Licence ? [![GitHub license](https://img.shields.io/github/license/Naereen/Korektor-clone)](https://github.com/Naereen/Korektor-clone/blob/master/LICENSE)

[Licence MIT](https://lbesson.mit-license.org/) (file [LICENSE](LICENSE)).
© [Philippe HELLUY](https://irma.math.unistra.fr/~helluy/), 2025/2026 ;
[Lilian BESSON](https://GitHub.com/Naereen), Septembre 2026.

[![Maintenance](https://img.shields.io/badge/Maintained%3F-yes-green.svg)](https://GitHub.com/Naereen/Korektor-clone/graphs/commit-activity)
[![Ask Me Anything !](https://img.shields.io/badge/Ask%20me-anything-1abc9c.svg)](https://GitHub.com/Naereen/ama)
[![ForTheBadge uses-badges](http://ForTheBadge.com/images/badges/uses-badges.svg)](http://ForTheBadge.com)
[![ForTheBadge uses-git](http://ForTheBadge.com/images/badges/uses-git.svg)](https://GitHub.com/)
