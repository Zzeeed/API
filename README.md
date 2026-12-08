# RT0705 - API REST de la vidéothèque

Tiers données du projet RT0705 : une API REST en Flask qui stocke les films dans MongoDB. Toutes les données échangées sont en JSON.

Le lancement, la modélisation et l'architecture générale sont dans le README de `rt0705-serveur`, qui contient aussi le Dockerfile et le docker-compose.

```
API/
├── tests_api.sh          tests curl de toutes les routes
└── app/
    ├── app.py            l'API
    └── data/
        └── videotheque.json   données de départ
```

L'API tourne dans le conteneur `api`, sur le port 5000 (5001 sur la VM).

## Hiérarchie des données

Dans MongoDB, les données sont sur trois niveaux : la base `videotheque`, la collection `films`, puis un document par film.

```
videotheque
└── films
    ├── { film 1 }
    ├── { film 2 }
    └── ...
```

MongoDB ajoute un `_id` (ObjectId) à chaque document. J'ai gardé en plus mon propre champ `id`, un entier, pour avoir des URL simples (`/films/3`) et le même format qu'avec le fichier JSON de départ. L'API ne renvoie jamais le `_id` : il est exclu dans les requêtes avec `{"_id": 0}`.

Côté REST, il y a deux ressources : la collection `/films` et un film `/films/<id>`.

Au démarrage, si la collection est vide, l'API la remplit avec `data/videotheque.json`. Ensuite, la base est gardée dans le volume `mongo-data`.

## Format JSON

Un film :

```json
{
  "id": 3,
  "titre": "Les Affranchis",
  "annee": 1990,
  "genre": "Policier",
  "duree": 146,
  "support": "Blu-ray",
  "realisateur": { "nom": "Scorsese", "prenom": "Martin" },
  "acteurs": [
    { "nom": "Liotta", "prenom": "Ray" },
    { "nom": "De Niro", "prenom": "Robert" },
    { "nom": "Pesci", "prenom": "Joe" }
  ]
}
```

`titre`, `realisateur`, `annee`, `genre` et `support` sont obligatoires, `annee` doit être un entier et `support` vaut DVD, Blu-ray ou Numérique. `duree` et `acteurs` sont facultatifs. Le réalisateur et chaque acteur sont des objets qui doivent au moins avoir un `nom`. L'`id` est donné par l'API.

MongoDB stocke ces objets imbriqués et ces tableaux tels quels dans le document, sans table séparée comme il en faudrait en SQL.

Réponse de `GET /films` :

```json
{
  "nombre": 2,
  "films": [
    { "id": 2, "titre": "Heat", "annee": 1995, "...": "..." },
    { "id": 3, "titre": "Les Affranchis", "annee": 1990, "...": "..." }
  ]
}
```

Erreur, et réponse d'une suppression :

```json
{ "succes": false, "message": "Film introuvable" }
{ "succes": true, "message": "Film 6 supprimé" }
```

Le fichier `videotheque.json` contient un objet avec un tableau `films` au même format.

## Routes

| Verbe | Route | Corps | Opération MongoDB | Codes |
|---|---|---|---|---|
| GET | /films | filtres `?titre=`, `?genre=`, `?support=`, `?acteur=` | find, trié par id | 200 |
| GET | /films/\<id\> | | find_one | 200, 404 |
| POST | /films | film sans id | insert_one | 201, 400 |
| PUT | /films/\<id\> | film complet | replace_one | 200, 400, 404 |
| DELETE | /films/\<id\> | | delete_one | 200, 404 |

400 = données invalides, 404 = film introuvable.

Quelques détails :

- Recherche : le titre est cherché avec `$regex` et l'option `i` (sans tenir compte des majuscules). Le texte est passé dans `re.escape` pour que des caractères comme `.` ou `*` ne soient pas interprétés. Genre et support doivent correspondre exactement. Pour l'acteur, le filtre porte sur `acteurs.nom` : MongoDB cherche dans chaque élément du tableau, donc `?acteur=niro` renvoie Heat et Les Affranchis.
- Ajout : je récupère le film avec le plus grand id, et le nouveau prend id + 1 (ou 1 si la base est vide). Cette partie est protégée par un `threading.Lock` pour éviter que deux ajouts en même temps aient le même id. `insert_one` ajoute un `_id` au film, je le retire avant de répondre.
- Modification : PUT remplace le film entier avec `replace_one`, un champ absent du corps disparaît donc du film. L'id de l'URL est remis dans le film pour qu'il ne change pas.
- Suppression : si `delete_one` n'a rien supprimé, le film n'existait pas, donc 404.

L'adresse de la base est dans la variable d'environnement `MONGO_URL` (`mongodb://root:example@mongo:27017/`), définie dans le docker-compose. `mongo` est le nom du service, Docker le résout vers le conteneur.

## Tests

`tests_api.sh` lance 12 requêtes curl et affiche la réponse et le code HTTP de chacune :

| Requête | Cas | Code attendu |
|---|---|---|
| GET /films | liste complète | 200 |
| GET /films?genre=Policier | recherche par genre | 200 |
| GET /films?titre=blade | recherche par titre | 200 |
| GET /films?acteur=niro | recherche par acteur, 2 films | 200 |
| GET /films/3 | un film | 200 |
| GET /films/99 | film inexistant | 404 |
| POST /films | ajout | 201 |
| POST /films | titre manquant | 400 |
| POST /films | réalisateur sans nom | 400 |
| PUT /films/6 | modification | 200 |
| DELETE /films/6 | suppression | 200 |
| DELETE /films/6 | déjà supprimé | 404 |

Le film ajouté est supprimé à la fin, donc la base revient à son état de départ.

Pour tester à la main :

```bash
curl http://localhost:5001/films
curl "http://localhost:5001/films?support=DVD"
curl -X POST http://localhost:5001/films -H "Content-Type: application/json" \
  -d '{"titre": "Dune", "annee": 2021, "genre": "Science-fiction", "duree": 155, "support": "Numérique", "realisateur": {"nom": "Villeneuve", "prenom": "Denis"}, "acteurs": [{"nom": "Chalamet", "prenom": "Timothée"}]}'
```

Et pour voir le contenu de la base :

```bash
docker exec mongo mongosh -u root -p example --quiet \
  --eval 'db.getSiblingDB("videotheque").films.find({}, {_id: 0}).toArray()'
```
