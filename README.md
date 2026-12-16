# libopt — Library Optimizer

libopt analyse vos bibliothèques Plex et cherche sur V3X
(ainsi que d'autres indexeurs Torznab si vous le souhaitez)
des releases plus sympathiques pour l'espace disque.

Vous lui indiquez vos préférences de résolution,
langues audio, sous-titres, groupes de release, etc.

Lors du « Scan », libopt conserve les infos, histoire de ne pas noyer
votre tracker préféré sous les requêtes API. Gardez donc toujours un
délai entre les requêtes.

## Ce qu'il faut :

- Docker avec Docker Compose (Linux, Synology, Unraid, Raspberry Pi…)
- Un serveur Plex
- Une clé API V3X (ou un autre indexeur Torznab)
- Le dossier de vos médias, accessible depuis la machine Docker

## Installation

Placez [`docker-compose.yml`](docker-compose.yml) et [`.env.example`](.env.example)
dans un même dossier, puis renommez `.env.example` en `.env`.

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
docker compose up -d --build
```

## Premier lancement

Tout se règle dans l'onglet **Settings** :

1. **Plex** : cliquez sur *Sign in with Plex*, connectez-vous sur la page
   plex.tv qui s'ouvre, puis choisissez votre serveur (ou saisissez son
   adresse, par exemple `http://192.168.1.10:32400`)
   
3. **Paths → Library path** : le dossier des médias *vu depuis le
   conteneur*. Par défaut `/data/media/video` (organisation TRaSH)
   
   Si vos médias sont ailleurs, mettez le chemin dans `LIBOPT_DATA` (fichier .env)
   libopt retrouve seul les fichiers Plex dans `/data`
   
5. **V3X** : collez votre clé API (https://v3x.club/settings?tab=integrations),
   puis cliquez sur *Test*
   
7. **Backup trackers** (facultatif) : indexeurs Torznab supplémentaires,
   interrogés dans l'ordre si V3X n'a rien correspondant à vos critères
   
9. **Plex libraries → profile** : choisissez un profil pour chaque
   bibliothèque à analyser (les autres sont ignorées).

Dans l'onglet **Profiles**, renseignez vos critères :
résolutions préférées, gain minimum (% et Go), langues exigées (MULTI, VOSTFR…),
sous-titres souhaités, groupes préférés, etc.

Le profil par défaut vise du 1080p MULTI avec audio français.

Enfin, onglet **Results** → *Start scan*.

Si vous modifiez votre profil de recherche ou que vous avez déjà
remplacé certaines suggestions, cliquez sur *Re-apply rules*.
Les résultats sont recalculés avec les infos déjà en cache.

## Bon à savoir

- Les infos sur les langues sont prises depuis Plex, ou à défaut le
  nom des fichiers (MULTI, VFF, VOSTFR…)
- V3X n'indique pas encore les sous-titres des releases (petit clin d'oeil
  à notre staff préféré, wink wink!)
- Certaines releases portent de mauvais identifiants TMDB/TVDB :
  n'hésitez pas à ouvrir la fiche et vérifier avant de télécharger
  un truc qui ne correspond pas !! (ex. One Piece live action Netflix vs One Piece anime)
- Les éléments non identifiés par Plex sont cherchés par nom et signalés

## Licence

MIT, voir [LICENSE](LICENSE).
