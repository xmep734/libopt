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
- Une clé API V3X (ou un autre indexeur Torznab) : https://v3x.club/settings?tab=integrations
- Le dossier de vos médias, accessible depuis la machine Docker

## Installation

N'oubliez pas d'adapter la commande d'installation avec votre propre chemin d'accès à vos vidéos !

Rappel important, n'exposez pas ce docker à Internet, il n'est pas conçu pour résister aux attaques. C'est un simple outil à utiliser sur votre poste en local ou sur votre LAN.

Linux :

```
docker run -d --name libopt -p 34444:34444 -e PUID=1000 -e PGID=1000 -v /chemin/vers/libopt-config:/config -v /chemin/vers/medias:/data:ro ghcr.io/xmep734/libopt
```

Unraid :

```
docker run -d --name libopt -p 34444:34444 -e PUID=99 -e PGID=100 -v /mnt/user/appdata/libopt:/config -v /mnt/user/data:/data:ro ghcr.io/xmep734/libopt
```

Méthode "manuelle" :

```
Téléchargez docker-compose.yml et .env.example dans un dossier.
Renommez .env.example en .env
Éditez .env et docker-compose.yml pour indiquer les dossiers à monter, ainsi que les droits utilisateur (PUID=99 et PGID=100 sur Unraid)

Une fois les fichiers prêts :
docker compose up -d
```



## Premier lancement

Définissez un mot de passe pour accéder à l'interface

Ensuite, tout se règle dans l'onglet **Settings** :

1. **Plex** : cliquez sur *Sign in with Plex*, connectez-vous sur la page
   plex.tv qui s'ouvre, puis choisissez votre serveur (ou saisissez son
   adresse, par exemple `http://192.168.1.10:32400`)
   
3. **Paths → Library path** : le dossier des médias *vu depuis le
   conteneur*. Par défaut `/data/media/video` (organisation TRaSH)
   
   Si vos médias sont ailleurs, mettez le chemin dans `LIBOPT_DATA` (fichier .env)
   libopt retrouve seul les fichiers Plex dans `/data`
   
5. **V3X** : collez votre clé API
   (seuls les droits Torznab RSS/lecture sont utilisés), puis cliquez sur *Test*
   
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
