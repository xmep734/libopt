# libopt — Library Optimizer

*[English version](README.en.md)*

libopt cherche sur V3X (et d'autres indexeurs Torznab) des releases plus
légères pour les films, séries et animés déjà présents dans votre
bibliothèque Plex, pour gagner de la place sans perdre ce qui compte :
résolution, langues audio, sous-titres, groupes.

libopt ne télécharge et ne supprime rien : il affiche une liste de
propositions dans une interface web, vous choisissez.

## Ce qu'il faut

- Docker avec Docker Compose (Linux, Synology, Unraid, Raspberry Pi…)
- Un serveur Plex
- Une clé API V3X (ou un autre indexeur Torznab)
- Le dossier de vos médias, accessible depuis la machine Docker

## Installation

```sh
git clone https://github.com/xmep734/libopt.git
cd libopt
cp .env.example .env
```

Modifiez `.env` :

| Variable | Rôle |
|---|---|
| `LIBOPT_PORT` | Port de l'interface web (par défaut 34444) |
| `LIBOPT_PUID` / `LIBOPT_PGID` | Utilisateur et groupe propriétaires du dossier de configuration. Linux : souvent 1000 / 1000 ; Unraid : 99 / 100 |
| `LIBOPT_CONFIG` | Dossier où libopt garde ses réglages et résultats (par défaut `./config`) |
| `LIBOPT_DATA` | Dossier qui contient vos médias. Il est monté en lecture seule : libopt ne peut rien y modifier |

Puis lancez :

```sh
docker compose up -d --build
```

et ouvrez `http://<adresse-du-serveur>:34444/`.

Pour mettre à jour plus tard :

```sh
git pull
docker compose up -d --build
```

## Premier lancement

Tout se règle dans l'onglet **Settings** :

1. **Plex** : cliquez sur *Sign in with Plex*, connectez-vous sur la page
   plex.tv qui s'ouvre, puis choisissez votre serveur (ou saisissez son
   adresse, par exemple `http://192.168.1.10:32400`).
2. **Paths → Library path** : le dossier des médias *vu depuis le
   conteneur*. Par défaut `/data/media/video` (organisation TRaSH Guides).
   Si vos médias sont ailleurs dans `LIBOPT_DATA`, adaptez ce chemin.
   libopt retrouve seul les fichiers de Plex sous `/data`, aucune
   correspondance de chemins à saisir.
3. **V3X** : collez votre clé API, puis cliquez sur *Test*.
4. **Backup trackers** (facultatif) : d'autres indexeurs Torznab, interrogés
   dans l'ordre quand V3X n'a rien de valable, ou à la demande avec le lien
   *Search backups* d'une ligne de résultat.
5. **Plex libraries → profile** : choisissez un profil pour chaque
   bibliothèque à analyser (les autres sont ignorées).

Dans l'onglet **Profiles**, réglez vos critères : résolutions préférées,
gain minimum (% et Go), langues audio exigées (MULTI, VOSTFR…), sous-titres
souhaités, groupes préférés ou bannis, packs de saison et séries complètes.
Le profil par défaut vise du 1080p MULTI avec audio français.

Enfin, onglet **Results** → *Start scan*. Après une modification de profil,
*Re-apply rules* recalcule les résultats sans refaire les recherches.

## Bon à savoir

- Les langues audio viennent des pistes connues de Plex ; à défaut, du nom
  du fichier (MULTI, VFF, VOSTFR…) ; à défaut, de la langue « supposée » du
  profil.
- V3X n'indique pas les sous-titres des releases : seuls ceux de vos
  fichiers actuels sont vérifiés et signalés.
- Certaines releases portent de mauvais identifiants TMDB/TVDB : vérifiez
  une release avant de remplacer un fichier.
- Les éléments que Plex n'a pas identifiés (sans ID ni année) sont cherchés
  par nom et signalés.

## Licence

MIT, voir [LICENSE](LICENSE).
