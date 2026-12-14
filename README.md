# Brisouf

Outil de bureau (macOS et Windows) pour suivre la rentabilité du brisage d'objets dans
Dofus : combien a coûté le craft, quelles runes le brisage a rapportées, et le bénéfice
réalisé.

L'outil reste un **observateur passif** : il lit des captures d'écran, sans jamais
interagir avec le client du jeu (pas de lecture mémoire, d'interception réseau
ni d'automatisation de clics).

## Principe

```
1. ACHATS     Capture des lignes d'achat du chat  →  coût total du craft
2. JOURNAL    Objet + nombre de crafts             →  ligne « coût d'achat », kamas obtenus vides
3. BRISAGE    Capture de « Résultat du concassage » →  runes × prix = valeur du brisage
4. ATTRIBUTION Résultat rattaché à la ligne du journal →  bénéfice = valeur des runes − coût
```

La détection (vision) et l'attribution (manuelle, avec suggestion) sont séparées :
une erreur de lecture ne fausse jamais le journal sans passer par une relecture.

## Fonctionnalités

### Achats

- Capture d'une zone du chat (`⌘⇧⌃4` sur macOS, `Win+Maj+S` sous Windows) puis `⌘V`
  (`Ctrl+V`) dans l'onglet, ou *Ouvrir une image…*.
- Les lignes `[00:04] 100 x [Corne de Boufton] (2 800 kamas)` sont reconnues par OCR ;
  les autres messages du chat sont ignorés, y compris ceux qui citent un objet
  (« [00:05] Bouftou : qui vend 10 x [Os de Chafer] (400 kamas) ? »).
- **Plusieurs captures** pour une liste trop longue : coller les captures l'une après
  l'autre (ou en ouvrir plusieurs à la fois). Les lignes communes à deux captures qui se
  chevauchent ne sont comptées qu'une fois, que le chat ait été descendu ou remonté ;
  coller deux fois la même capture n'ajoute rien. Un même lot acheté plusieurs fois de
  suite reste bien compté plusieurs fois.
- Les lignes s'affichent dans un tableau modifiable (corriger, ajouter, supprimer) ;
  le total et le coût par craft se recalculent en direct.
- *Ajouter au journal* crée une ligne avec l'objet, le nombre de crafts et le coût.

### Brisage

- *Définir la zone…* : tracer un rectangle autour de la fenêtre « Résultat du concassage ».
- *Analyser la zone* pour une lecture ponctuelle, ou *Surveillance automatique* :
  une capture par seconde, un résultat par ouverture de la fenêtre (deux brisages
  identiques successifs comptent bien deux fois). Une capture peut aussi être collée.
- Pour chaque objet détruit, l'outil lit : nom, coefficient, nombre d'objets, runes
  et quantités. Les runes réparties sur plusieurs lignes sont rattachées au même objet,
  et une rune sans nombre affiché compte pour 1.
- **Apprentissage des runes** : la première fois qu'une icône apparaît, on choisit son
  nom dans la liste des runes ; l'icône est mémorisée et reconnue ensuite
  automatiquement, y compris les runes qui ne diffèrent que par la couleur d'un reflet.
- Les prix saisis lors de la relecture deviennent les prix courants des runes.
- Un même objet brisé plusieurs fois donne une ligne par objet : une rune nommée ou un
  prix saisi sur une ligne est reporté sur les mêmes runes des autres lignes.
- *Enregistrer automatiquement si tout est reconnu* supprime la relecture une fois
  toutes les runes connues.

### Journal

- Par ligne : date, objet, crafts, coût, coût par craft, coefficient, kamas après brisage,
  bénéfice.
- Le coefficient vient des résultats attribués. Pour un brisage en plusieurs fois, c'est
  la moyenne pondérée par le nombre d'objets, avec les extrêmes : « 95 % (90–110) ».
- Panneau *Résultats de brisage à attribuer* : sélectionner un résultat présélectionne
  la ligne la plus récente du même objet ; double-clic pour attribuer.
- Une ligne peut recevoir plusieurs résultats : brisages en plusieurs fois, ou plusieurs
  objets d'un même brisage (chaque objet détruit donne son propre résultat).
- Le prix des runes est **figé au moment du brisage** : le bénéfice d'une ligne
  ne change pas quand les prix évoluent.

### Recherche

Rentabilité théorique d'un objet avant de le crafter :

- Saisir le nom de l'objet (`⌘F` / `Ctrl+F`) : 3 600 équipements, recherche par morceau
  de nom, niveau et type affichés dans la liste ; un nom complet tapé ou collé suffit. En
  cas de faute de frappe, des noms proches sont proposés. L'accueil propose les objets du
  journal.
- Prix d'achat par craft (`30000`, `30 000`, `30k` ou `1,5M`) et coefficient actuel,
  pré-remplis avec le dernier coût du journal et le dernier coefficient brisé pour cet objet.
- Quatre chiffres clés : meilleur choix (et son avance sur le suivant), kamas attendus,
  bénéfice, coefficient à partir duquel c'est rentable.
- **Jet de l'objet** : jet moyen (par défaut), jet parfait ou pire jet. Tous les calculs
  suivent ce choix ; la colonne *Jet* affiche la valeur retenue pour chaque ligne.
- **Meilleur choix** et **coefficient minimum pour être rentable**.
- **Avec ou sans focus** : kamas, bénéfice et coefficient minimum pour chaque option
  (sans focus, ou focus sur chacune des runes de l'objet). La valeur étant proportionnelle
  au coefficient, le meilleur choix ne dépend pas du coefficient : seul le seuil de
  rentabilité en dépend.
- **Bénéfice espéré selon le coefficient**, sans focus et avec le meilleur focus.
- Détail par effet : jet, rune obtenue, nombre de runes attendu, prix et valeur. Un prix
  manquant est signalé (compté 0) et peut être saisi directement dans le tableau.

Formule (jet choisi, niveau N de l'objet) :

```
poids d'une ligne = jet × puissance de l'effet × N × 0,015 + 1
runes             = poids × coefficient / poids de la rune de base
focus             = poids de la ligne + ½ × poids des autres lignes, en runes de la ligne
```

Le brisage ne donne que des runes de base (Rune Fo, pas Pa ni Ra) ; la partie décimale
est la chance d'une rune de plus, l'outil en garde l'espérance. La formule sans focus est
vérifiée sur de vrais brisages (`tests/test_theory.py`). Celle du focus vient des
calculateurs communautaires et n'est pas encore vérifiée sur un vrai brisage.
Les lignes de dégâts des armes et les effets négatifs ne donnent pas de rune.

### Prix des runes

- **Relevé à l'HDV par capture** : *Définir la zone…* autour de la fenêtre d'achat
  d'une rune, puis *Surveillance automatique* : il suffit d'ouvrir les
  fenêtres d'achat des runes, une par une.
  La zone est capturée toutes les 100 ms. Deux captures stables déclenchent la lecture
  du prix. Attends la confirmation avant de passer à la rune suivante.
  *Lire la zone* fait un relevé ponctuel.
- **Confirmation** : chaque prix enregistré s'affiche en vert (« ✓ Rune Vi : 159 kamas
  enregistré — rune suivante ») avec un son discret ; un échec s'affiche en rouge avec un
  autre son (macOS : Glass et Basso ; Windows : clic de l'explorateur et « ding »). On
  peut donc enchaîner les runes sans quitter le jeu des yeux. Une même fenêtre relue
  (survol) ne sonne pas deux fois ; *Signal sonore* coupe le son.
- L'outil lit le nom, le prix moyen et le prix des lots de 1, 10, 100 et 1 000
  (y compris un prix affiché en rouge).
- **Prix retenu** (par défaut) : moyenne des prix unitaires des lots, en écartant ceux
  qui s'éloignent de plus de 20 % de la médiane. Exemple : Rune Vi à 116 / 158 / 159 / 160
  par rune → le lot de 1 est écarté, prix retenu 159. Autres modes : prix unitaire le
  plus bas, lot de 1, 10 ou 100, prix moyen du jeu.
- Tous les relevés sont conservés : changer de mode recalcule les prix relevés, sans
  toucher aux prix saisis à la main (colonne *Source* : HDV ou Saisi).
- **Runes Pa et Ra** : inutile de relever leur prix, le brisage ne donne que des runes
  de base. Attention, « Rune Ga Pa » et « Rune Ga Pme » sont, elles, des runes de base.
- Seules les runes de la liste officielle (105 runes, issue de [DofusDB](https://dofusdb.fr))
  sont acceptées, en correspondance exacte : « Rune Pa Vi » et « Rune Ra Vi » ne
  diffèrent que d'une lettre.

## Installation

Prérequis : [uv](https://docs.astral.sh/uv/). L'OCR utilise Apple Vision sur macOS et
[RapidOCR](https://github.com/RapidAI/RapidOCR) (modèles PP-OCRv6 en français) ailleurs ;
ces modèles sont téléchargés au premier lancement.

```sh
brew install uv                  # macOS
winget install astral-sh.uv      # Windows
uv sync
uv run brisouf
```

uv installe Python 3.12 et les dépendances dans le projet, sans toucher au système.

**Capture de zone** :

- macOS : elle nécessite l'autorisation *Enregistrement de l'écran* (Réglages Système →
  Confidentialité et sécurité) pour le terminal qui lance l'outil.
- Windows : la fenêtre du jeu doit être visible, en mode fenêtré ou fenêtré sans bordure
  (une fenêtre réduite ou en plein écran exclusif donne une capture vide).

Une capture vide est signalée par l'outil.

### Application Windows

```sh
uv run scripts/build_windows.py
```

Construit `E:\Documents\Brisouf\Brisouf.exe` (dossier à garder entier), sans console et
avec les modèles d'OCR inclus : pas de téléchargement au premier lancement. Fermer
Brisouf avant de reconstruire, sinon Windows bloque le remplacement des fichiers.

Le script se lance depuis WSL ou depuis Windows ; il nécessite uv côté Windows
(`winget install astral-sh.uv`, ou l'installeur officiel dans PowerShell :
`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`).
Depuis WSL, le projet est copié dans `%LOCALAPPDATA%\Brisouf\build` puis construit par
le uv de Windows : PyInstaller ne produit un `.exe` que sous Windows. Le runtime MSVC
embarqué est celui de PySide6 (`scripts/brisouf.spec`) : celui du Python installé par uv
est trop ancien pour Qt, et l'application se fermerait sans message au lancement.

## Fonctionnement de la vision

Analyse de la fenêtre « Résultat du concassage » (`src/brisage/vision/concassage.py`) :

1. **Cases de runes** repérées à leur couleur de fond, puis regroupées en lignes ;
   la capture est ramenée à une taille de case de référence (écran Retina).
2. **Quantités** : les chiffres, d'un blanc pur, sont isolés de l'icône (dont les parties
   blanches sont légèrement grises ou crème), nettoyés, puis lus ensemble par l'OCR.
   Chaque nombre est écrit deux fois et les deux lectures doivent concorder ; en cas de
   doute la case reste vide (en rouge) plutôt que fausse.
   Un nombre non lu est relu une seconde fois avec un trait épaissi (chiffre d'un pixel
   d'épaisseur posé sur une icône claire, sur une capture réduite).
3. **Nom et coefficient** : OCR de la fenêtre, texte à gauche des runes.
4. **Icônes** (`library.py`) : comparaison aux modèles appris, en comptant les pixels
   nettement différents hors zone des chiffres. Le seuil est strict : une rune capturée
   à une autre taille que lors de son apprentissage peut rester inconnue (on la nomme une
   fois de plus, ce qui ajoute un modèle), mais n'est jamais prise pour une autre.

La lecture est fiable lorsque les cases font au moins ~36 px dans la capture
(fenêtre du jeu de taille normale) ; en dessous, un avertissement invite à vérifier.

## Structure

```
src/brisage/
  parsing.py         lignes d'achat du chat
  ocr.py             OCR : Apple Vision (macOS), RapidOCR (ailleurs)
  db.py              base SQLite (journal, résultats, icônes, prix) et migrations
  runes.py           liste des runes (data/runes.json)
  theory.py          brisage théorique : runes attendues, focus, seuil de rentabilité
  vision/
    concassage.py    analyse de la fenêtre de résultat
    hdv.py           lecture de la fenêtre d'achat et calcul du prix retenu
    library.py       reconnaissance et apprentissage des icônes
  ui/                interface PySide6 (un fichier par onglet, capture d'écran, dialogues)
tests/               tests pytest, avec de vraies captures dans fixtures/
scripts/
  build_windows.py   construction de l'application Windows (avec brisouf.spec)
  import_items.py    génération des données des objets
```

## Données

Tout est stocké localement dans `brisage.db` (journal, résultats de brisage, icônes
apprises, prix) :

- macOS : `~/Library/Application Support/Brisage/`
- Windows : `%APPDATA%\Brisage\`
- Linux : `~/.local/share/Brisage/`

Les nouvelles versions ajoutent leurs colonnes automatiquement, sans perte de données.

### Actualiser les données du jeu

`dofusdb-fetcher` télécharge et valide les données brutes de DofusDB. Le script
Brisouf importe un export local et applique les règles de brisage aux collections
complètes `items` et `effects`. Les équipements et les runes proviennent ainsi
du même export, dont le manifeste fournit la version du jeu.

Avec Rust stable, compiler le binaire `dofusdb` depuis la racine des sources de
`dofusdb-fetcher` avec `cargo build --locked --workspace --release`. Le binaire
se trouve dans `target/release/dofusdb` (`dofusdb.exe` sous Windows).
Si le binaire est déjà compilé, utiliser son chemin directement.

Depuis la racine de Brisouf, voici une mise à jour complète avec les deux
projets côte à côte, sous macOS ou Linux.

```sh
dofusdb=../dofus-fetcher/target/release/dofusdb
export_dir="$(mktemp -d)" &&
  "$dofusdb" --version &&
  "$dofusdb" fetch --require-version --out "$export_dir" items effects &&
  "$dofusdb" validate "$export_dir" &&
  uv run python scripts/import_items.py --export "$export_dir"
```

Utiliser un nouveau répertoire hors du dépôt et des collections sans filtre.
Si un export complet existe déjà, valider ce répertoire avec
`dofusdb validate` puis lancer la même commande d'import. Conserver le manifeste
et ses fichiers bruts ensemble pour pouvoir reproduire l'import de cette
version. Attendre la fin de l'acquisition avant de lancer l'import.

Vérifier les changements dans `src/brisage/data/` après l'import, en particulier
les ajouts et retraits de noms de runes signalés par le script. Versionner
`items.json`, `rune_effects.json` et `runes.json` générés. Brisouf utilise ces
trois fichiers embarqués, y compris dans sa distribution Windows. Rust et
l'accès à DofusDB servent uniquement à l'actualisation des données.

Si l'import a été interrompu de force et que `src/brisage/data/.import-items/`
subsiste, vérifier qu'aucun import n'est actif. Déplacer ce dossier hors de
`data/` pour conserver les sauvegardes éventuelles, puis relancer l'import
avec l'export validé.

## Tests

```sh
uv run pytest
```

Les tests de vision et d'OCR s'exécutent sur de vraies captures du jeu, à plusieurs
échelles, avec le moteur OCR de la plateforme.

Une capture mal lue fait un bon test : l'ajouter dans `tests/fixtures/` avec les valeurs
attendues dans `tests/test_vision.py`. Le seuil de blancheur des chiffres
(`_DIGIT_MIN_WHITE` dans `concassage.py`) est le réglage le plus sensible : sans erreur
entre 218 et 230 sur les captures actuelles, il est fixé à 224.

## Pistes

- Utiliser la liste des objets (déjà importée pour la Recherche) dans le champ « Objet » des Achats.
- Vérifier la formule du focus sur un vrai brisage avec focus.
- Attribuer plusieurs résultats d'un coup (sélection multiple dans le Journal).
- Lecture des estimations du jeu (valeur des objets détruits et des runes obtenues).
