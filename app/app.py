import os
import re
import json
import threading
from flask import Flask, jsonify, request
from pymongo import MongoClient

app = Flask(__name__)
app.json.ensure_ascii = False  # pour garder les accents dans les réponses

FICHIER = "data/videotheque.json"
SUPPORTS = ["DVD", "Blu-ray", "Numérique"]
verrou = threading.Lock()  # évite deux ajouts avec le même id

client = MongoClient(os.environ.get("MONGO_URL", "mongodb://root:example@mongo:27017/"))
collection = client["videotheque"]["films"]


def initialiser():
    # premier lancement : la base est vide, on la remplit avec le fichier JSON
    if collection.count_documents({}) == 0:
        with open(FICHIER, encoding="utf-8") as f:
            collection.insert_many(json.load(f)["films"])


def est_personne(p):
    # une personne (réalisateur ou acteur) doit au moins avoir un nom
    return isinstance(p, dict) and isinstance(p.get("nom"), str) and p["nom"].strip() != ""


def est_valide(film):
    if not isinstance(film, dict):
        return False
    for champ in ["titre", "annee", "genre", "support"]:
        if not film.get(champ):
            return False
    if not isinstance(film["annee"], int) or film["support"] not in SUPPORTS:
        return False
    if not est_personne(film.get("realisateur")):
        return False
    acteurs = film.get("acteurs", [])
    return isinstance(acteurs, list) and all(est_personne(a) for a in acteurs)


def erreur(message, code):
    return jsonify({"succes": False, "message": message}), code


@app.route("/films", methods=["GET"])
def lister_films():
    filtre = {}

    titre = request.args.get("titre")
    genre = request.args.get("genre")
    support = request.args.get("support")
    acteur = request.args.get("acteur")

    if titre:
        # recherche partielle, sans tenir compte des majuscules
        filtre["titre"] = {"$regex": re.escape(titre), "$options": "i"}
    if genre:
        filtre["genre"] = genre
    if support:
        filtre["support"] = support
    if acteur:
        # MongoDB cherche dans chaque élément du tableau acteurs
        filtre["acteurs.nom"] = {"$regex": re.escape(acteur), "$options": "i"}

    # {"_id": 0} : on ne renvoie pas l'identifiant interne de MongoDB
    films = list(collection.find(filtre, {"_id": 0}).sort("id"))
    return jsonify({"nombre": len(films), "films": films})


@app.route("/films/<int:id_film>", methods=["GET"])
def lire_film(id_film):
    film = collection.find_one({"id": id_film}, {"_id": 0})
    if film is None:
        return erreur("Film introuvable", 404)
    return jsonify(film)


@app.route("/films", methods=["POST"])
def ajouter_film():
    film = request.get_json(silent=True)
    if not est_valide(film):
        return erreur("Données invalides", 400)

    with verrou:
        # nouvel id = plus grand id existant + 1
        dernier = collection.find_one(sort=[("id", -1)])
        film["id"] = dernier["id"] + 1 if dernier else 1
        collection.insert_one(film)

    film.pop("_id")  # ajouté par insert_one
    return jsonify(film), 201


@app.route("/films/<int:id_film>", methods=["PUT"])
def modifier_film(id_film):
    nouveau = request.get_json(silent=True)
    if not est_valide(nouveau):
        return erreur("Données invalides", 400)

    nouveau.pop("_id", None)
    nouveau["id"] = id_film  # l'id ne change jamais
    # PUT remplace le film entier
    resultat = collection.replace_one({"id": id_film}, nouveau)
    if resultat.matched_count == 0:
        return erreur("Film introuvable", 404)

    return jsonify(collection.find_one({"id": id_film}, {"_id": 0}))


@app.route("/films/<int:id_film>", methods=["DELETE"])
def supprimer_film(id_film):
    resultat = collection.delete_one({"id": id_film})
    if resultat.deleted_count == 0:
        return erreur("Film introuvable", 404)

    return jsonify({"succes": True, "message": f"Film {id_film} supprimé"})


if __name__ == "__main__":
    initialiser()
    app.run(host="0.0.0.0", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
