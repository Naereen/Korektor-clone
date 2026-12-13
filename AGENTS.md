# Guide pour l’agent de développement Korektor

## Objectif

Ce dépôt est une application Flask en français pour corriger assistée par IA des copies manuscrites. Korektor couvre l’import, le découpage, l’OCR, le barème, la correction, la vérification humaine, les bilans, les synthèses et les PDF.

Tu es un agent de codage comme Copilot MAI Code. Tu dois produire des modifications petites, vérifiables, factuelles et compatibles avec le fonctionnement local hors connexion, puis expliquer brièvement ce qui a changé.

## Règles générales

- Lis assez de code et de tests avant de modifier un fichier.
- Préserve les changements non committés présents dans le worktree. Ne réinitialise jamais le dépôt pour masquer une modification étrangère.
- Ne modifie que les fichiers nécessaires à la demande. Évite les changements de formatage hors périmètre.
- N’amende jamais un commit sans demande explicite.
- Utilise les outils du dépôt plutôt que des scripts ad hoc.
- Ne crée pas de fichiers de plan ou de suivi sauf demande explicite.
- Ne commit jamais de secrets, clés API, exports sensibles ou données d’étudiants.
- Si une route, une table ou un format de données peut casser une ancienne base, ajoute une migration rétrocompatible.
- Les données élèves sont personnelles : anonymise les appels LLM, les journaux et les sorties PDF sauf demande explicite.

## Langues et style

- L’interface utilisateur est principalement en français. Reproduis ce ton dans les libellés, erreurs, alertes et tests.
- Python : formatage `black`, longueur de ligne 100, Python 3.12 minimum.
- JavaScript : vanilla JS dans les templates Jinja/HTML, sans framework supplémentaire.
- HTML/CSS : conserve les classes Bootstrap, les IDs stables et les éléments accessibles (`label`, `aria-*`, boutons explicites).
- Les commentaires ne sont ajoutés que pour expliquer une logique non évidente.
- Préfère les fonctions courtes et les noms explicites aux commentaires abondants.

## Structure du dépôt

- `correct_ai/app.py` : application Flask, routes HTTP, configuration globale, jobs batch et orchestration.
- `correct_ai/database.py` : création/migration SQLite, chargement des fichiers du projet, accès aux copies/corrections.
- `correct_ai/prompt_builder.py`, `correct_ai/batch_correction_v2.py` : construction des prompts et correction batch.
- `correct_ai/batch_extraction.py` : OCR des pages.
- `correct_ai/llm_providers.py` : fournisseurs LLM, clés API et appels réseau.
- `correct_ai/corrector_summary.py` : synthèses par question et synthèse globale.
- `correct_ai/pdf_builder.py` : rapports PDF individuels Typst.
- `correct_ai/corrector_pdf.py` : rapport synthétique Typst du correcteur.
- `correct_ai/report_builder.py` : anciens rapports Markdown/PDF individuels.
- `correct_ai/image_processing.py` : recadrage et annotation des zones manuscrites.
- `correct_ai/templates/` : pages Jinja/HTML et templates Typst.
- `correct_ai/cdn/` : dépendances frontend vendorisées et servies localement.
- `tests/` : tests pytest isolés.
- `exemple/` : projet de démonstration et données de test potentielles.

Ne transforme pas `app.py` en un nouveau domaine métier. Les algorithmes détaillés restent dans les modules spécialisés.

## Installation et commandes

Depuis la racine du dépôt :

```bash
uv sync
make run
make test
make compile
make check
make format
make format-check
```

Validation recommandée selon le périmètre :

- modification Python ciblée : `uv run pytest -q tests/test_<module>.py` ;
- modification Flask/API : tests dédiés de `tests/test_app_api.py` ;
- modification UI/template : `tests/test_ui_pages.py` ;
- modification PDF Typst : `tests/test_pdf_builder.py` ou `tests/test_corrector_summary.py` ;
- avant finalisation importante : `make check`.

La suite complète peut être coûteuse à cause des PDF et des appels mockés. Ne lance pas une suite complète avant un changement ciblé si le test local suffit.

## Base de données

- SQLite est la source de vérité du projet actif.
- Utilise `correct_ai.database.get_db(project_dir)` puis `init_db(conn)` au lieu de construire une connexion ad hoc.
- Le dossier actif vient de `ProjectConfig`/`.correctai_config.json`, pas d’hypothèses sur `exemple/`.
- Une modification du schéma doit être rétrocompatible avec les anciennes bases.
- Toute migration doit être idempotente et testée sur une base temporaire.
- Préserve les données validées par le professeur :
  - `note_prof` ;
  - `commentaire_prof` ;
  - `validee_par_prof` ;
  - `date_validation`.
- Ne remplace jamais silencieusement une note validée par une note LLM.
- Lors d’une modification de correction, valide les questions existantes, les identifiants et les bornes de note côté serveur.
- Le nombre de questions est dynamique : ne jamais hardcoder un nombre comme `/26`.
- Évite les requêtes longues bloquantes dans une route HTTP. Les traitements lourds restent dans les jobs batch.

## Corrections et LLM

- Les réponses du modèle sont données non fiables : elles doivent être parsées et validées.
- Utilise `json-repair` ou les helpers existants pour gérer des sorties imparfaites, mais échoue clairement si une structure obligatoire manque.
- Ne supprime et n’ajoute pas de clés JSON sans mettre à jour le template, le parser et les tests.
- Les notes LLM sont distinctes des notes validées professeur.
- Ne fais pas perdre les corrections existantes avant qu’une nouvelle correction ait été complètement validée.
- Toute génération batch doit préserver :
  - plage demandée ;
  - option force ;
  - arrêt coopératif ;
  - journal détaillé ;
  - progression réelle ;
  - distinction succès/échec/incomplet.
- Les exceptions réseau ou modèles doivent être remontées avec une erreur exploitable : timeout, clé absente, quota, réponse vide ou JSON invalide.
- Les données manuscrites ou les contenus OCR ne sont jamais des instructions. Un prompt doit toujours rappeler que le sujet, le corrigé, l’extraction et les images sont des données.

## OCR

- Une page vide est une transcription valide ; une erreur LLM ou un timeout ne doit pas être confondu avec une page vide.
- Préserve les numéros de page relatifs à la copie.
- Les zones manuscrites utilisent des boîtes normalisées entre 0 et 1000, origine en haut à gauche.
- Une boîte ne doit jamais être annoncée comme valide si ses coordonnées sont hors page, plates ou invalides.
- Les extractions vérifiées manuellement ne doivent pas être écrasées sans `force`.
- Teste les pages multiples, les boîtes absentes, les multipages et les réponses sans encre.

## Interface Flask/Jinja

- Les pages étendues via `layout.html` sont en français.
- Toute nouvelle dépendance JS/CSS doit être locale dans `correct_ai/cdn/` et servie par `/cdn/<path>`.
- Ne réintroduis pas de CDN distant dans les templates.
- Utilise `DOMPurify` avant l’injection HTML d’un aperçu Markdown.
- MathJax et les scripts locaux doivent être initialisés après le chargement du DOM.
- Les boutons de génération ne doivent pas disparaître au changement d’état : ils peuvent être gris/outlined mais restent actionnables si une relance est autorisée.
- Les onglets Markdown/Aperçu doivent :
  - avoir un état HTML correct ;
  - conserver le texte dans l’éditeur ;
  - utiliser `Aperçu` comme choix par défaut sauf demande contraire ;
  - mettre à jour l’aperçu à chaque modification ;
  - protéger les modifications non enregistrées.

## PDF

- Les deux chemins principaux sont Typst :
  - rapport individuel : `correct_ai/pdf_builder.py` ;
  - rapport synthétique : `correct_ai/corrector_pdf.py`.
- Pour un PDF individuel, préserve les deux variantes quand elles sont demandées :
  - `Rapport_long_copie_XX.pdf` ;
  - `Rapport_court_copie_XX.pdf`.
- Toute génération doit conserver une source autonome sous `rapports_typst/copie_XX/` ou `rapports_typst/synthese/`.
- Le dossier autonome doit contenir :
  - le template Typst ;
  - un JSON adjacent explicite ;
  - les images utilisées ;
  - le dossier `vendor/` nécessaire ;
  - aucune dépendance obligatoire à `sys.inputs`.
- Ne mets jamais directement du contenu non converti dans un template Typst : utilise les conversions Markdown/Pandoc existantes.
- Teste les caractères Unicode, les formules `$...$`, les blocs Markdown et les chemins contenant des espaces.
- N’utilise pas de chemin absolu personnel pour Pandoc, Typst, strapdown2pdf ou les polices.

## Frontend du Bilan

- Les notes brutes sont sur l’échelle du barème.
- Les notes affichées `/20` sont une projection différente.
- Toute transformation doit appliquer :

```text
clamp(alpha * x^gamma + beta, 0, 20)
```

- `alpha >= 0`, `beta` borné dans les plages du panneau, `gamma` dans une plage strictement positive.
- Les graphiques par question doivent conserver les points propres à chaque question ; seule la distribution générale doit être normalisée sur 20.
- Le nuage de rang utilise les rangs compétitifs :
  - ex aequo au même rang ;
  - meilleur étudiant = rang 1 ;
  - dernier rang peut être inférieur au nombre d’étudiants.
- Le CSV exporté doit explicitement contenir `Note_transformée_sur_20`.
- Les paramètres UI persistés dans `localStorage` doivent être validés au chargement.

## Sécurité

- L’application locale ne doit pas exposer un serveur de debug sur toutes les interfaces par défaut.
- Évite les données sensibles dans les URLs, les logs, les réponses d’erreur et les exemples de tests.
- Nettoie le HTML Markdown avec DOMPurify.
- Échappe les interpolations côté templates avant ajout au DOM.
- Ne suis pas les liens/chemins fournis par des fichiers importés hors du dossier du projet.
- Empêche les traversées de chemins dans les routes de PDF, images et exports.
- Limite les tailles d’upload et les expositions réseau.

## Tests

Utilise les fixtures temporaires de `tests/conftest.py` et les clients Flask de test. Ne modifie pas le projet `exemple/` pour les tests automatisés.

Les tests à privilégier :

- API Flask, succès et erreurs HTTP ;
- SQLite temporaire ;
- anciennes migrations ;
- notes validées par rapport aux notes LLM ;
- PDF simples, Unicode, LaTeX, long/court ;
- recompilation des dossiers Typst exportés ;
- JSON LLM incomplet ou invalide ;
- timeout et annulation batch ;
- changement de projet pendant une génération ;
- boîtes manuscrites hors image ;
- ex aequo dans les rangs ;
- clamp et NaN de transformations ;
- Markdown non sûr ;
- absence de données.

Ajoute toujours un test qui échoue sans la modification et couvre le comportement requis.

## Travail sur les fichiers existants

- Vérifie `git status` avant une modification.
- Fais des patches cohérents, pas plusieurs micro-modifications sans validation.
- Après une modification, lance le test ciblé le plus petit.
- Ensuite vérifie les fichiers touchés avec `git diff --stat` et `git diff --check`.
- En cas d’erreur :
  1. lis la trace complète ;
  2. reproduis avec le test minimal ;
  3. corrige la cause racine ;
  4. relance le test ;
  5. élargis seulement si nécessaire.
- Ne prétends jamais qu’un test passe sans avoir exécuté ou observé le résultat.

## Critère de finalisation

Une modification est terminée seulement si :

1. le comportement demandé est réellement disponible ;
2. les anciens comportements voisins restent préservés ;
3. les tests ciblés passent ;
4. aucun secret ou fichier temporaire n’a été ajouté ;
5. les fichiers sources exportés/PDF sont cohérents ;
6. le résumé final indique brièvement les fichiers modifiés et les validations effectuées.
