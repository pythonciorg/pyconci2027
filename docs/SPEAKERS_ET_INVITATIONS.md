# Speakers, courriers, invitations et programme

- [Mettre le serveur à jour](#mettre-le-serveur-à-jour)
- [Utiliser l'admin](#utiliser-ladmin)
- [Pour le dev front](#pour-le-dev-front)

## Mettre le serveur à jour

Le nouveau code a besoin de nouvelles colonnes : **lancer la migration juste après la mise à jour**. Entre les deux, les commandes et les speakers répondent en erreur.

```bash
cp .env ../env-serveur.sauvegarde
docker compose exec -T db pg_dump -U pycon_admin pyconci > ../avant-speakers.sql
git pull
cp ../env-serveur.sauvegarde .env
docker compose up -d --build
docker compose exec api alembic upgrade head
```

Ensuite, reconstruire l'interface admin (`npm ci && npm run build` dans `admin/`) et publier `admin/dist`.

À vérifier dans le `.env` du serveur :

| Variable | Valeur |
|---|---|
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Remplies, sinon aucun courrier ne part. |
| `PUBLIC_API_URL` | Facultative. Par défaut `https://api.pycon.ci` : sert aux photos et aux liens personnels. |
| `UPLOAD_DIR` | Facultative. Par défaut `uploads/`, dans le dossier du projet. |

**Nginx** refuse par défaut les fichiers de plus de 1 Mo. Pour recevoir les présentations, ajouter dans le bloc `server` de `api.pycon.ci`, puis recharger Nginx :

```nginx
client_max_body_size 25m;
```

Sans ce réglage, les photos passent (elles sont réduites avant l'envoi), mais les présentations de plus de 1 Mo sont refusées. Le speaker peut alors donner un lien.

Le dossier `uploads/` n'est ni dans Git, ni dans la sauvegarde de la base : le sauvegarder à part.

## Utiliser l'admin

1. **Catégories de billets** : vérifier qu'il reste assez de places pour les speakers. Chaque billet offert prend une place.
2. **Codes d'invitation** → *Générer un code* : choisir la catégorie et le nombre de speakers. Laisser « Réservé aux speakers » activé : le code ne marche alors qu'avec l'adresse d'un speaker.
3. **Propositions CFP** : accepter ou refuser. Aucun email ne part à ce moment.
   **Thématique** : ouvrir une proposition et choisir une autre thématique dans la liste. Le titre et le texte du speaker ne changent pas. *Gérer les thématiques* permet d'en ajouter ou d'en renommer (admin seulement).
4. **Courriers** : relire le texte, ajouter le code d'invitation, *Aperçu*, *M'envoyer un test*, *Enregistrer*, puis *Envoyer aux N restants*. Garder la page ouverte pendant l'envoi. En cas d'erreur, relancer : ceux qui l'ont déjà reçu ne le reçoivent pas deux fois.
5. **Speakers** : *Ajouter un speaker* pour un invité ou une candidature tardive. Après l'enregistrement, déposer sa photo et *Ajouter un sujet* : ce sujet est accepté d'office et devient disponible dans le programme. Ensuite, lui envoyer le courrier « Information aux speakers ». Un speaker accepté au CFP est masqué du site tant que « Sur le site » n'est pas activé.
6. **Programme** : ajouter les salles, puis les sessions. Le menu « Remplir avec une proposition acceptée » évite de recopier.

Mise en forme des courriers : `**gras**`, `# Titre`, `- élément de liste`. Une ligne vide sépare deux paragraphes, et les adresses `https://` deviennent cliquables.

Gmail limite le nombre d'emails par jour (environ 500 pour un compte gratuit).

## Pour le dev front

### Ce qui change

| Route | Changement |
|---|---|
| `GET /speakers/`, `GET /speakers/{id}` | Ne renvoient que les speakers publiés, avec deux champs en plus : `links` et `talks`. |
| `photo_url` | Peut maintenant pointer vers `https://api.pycon.ci/speakers/{id}/photo?v=...`. À utiliser telle quelle dans `<img src>`. |
| `GET /program` | Trié par heure de début, avec `speaker` (`id`, `name`, `photo_url`) en plus. `null` sans speaker, ou si le speaker est masqué. |
| `GET /topics` | Nouvelle route : liste des thématiques. |

### Page des speakers

`GET /speakers/` donne tout pour la liste, et `GET /speakers/{id}` pour la page d'un speaker. Sans authentification.

```json
{
  "id": 1,
  "name": "Fatou Koné",
  "bio": "Data engineer à Abidjan",
  "photo_url": "https://api.pycon.ci/speakers/1/photo?v=edd7c1fb",
  "links": [{ "label": "LinkedIn", "url": "https://linkedin.com/in/fatou" }],
  "talks": [
    {
      "title": "Pandas en pratique",
      "description": "…",
      "topic": "data-science",
      "level": "debutant",
      "format": "atelier",
      "start_at": null,
      "end_at": null
    }
  ]
}
```

- `photo_url` et `bio` peuvent être `null` : prévoir un avatar par défaut.
- Utiliser `links` pour les réseaux sociaux. `social_links` est le texte brut saisi par le speaker.
- `start_at` et `end_at` sont remplis quand le sujet est au programme. `format` peut être `null`.
- `bio` et `description` sont du texte simple : ne pas les insérer comme du HTML.

### Thématiques

L'équipe peut maintenant ajouter et renommer des thématiques : **remplacer la liste écrite en dur dans le formulaire CFP par `GET /topics`**.

```json
[{ "id": 2, "slug": "web", "name": "Développement web", "name_en": "Web development" }]
```

Envoyer `slug` dans `topic`, et afficher `name` (ou `name_en` en anglais, s'il n'est pas `null`). Les six valeurs actuelles gardent le même `slug`. Tant que le site garde sa liste, une nouvelle thématique n'est pas proposée aux candidats et s'affiche avec son `slug`.

### Billet gratuit avec un code

Facultatif : l'espace speaker permet déjà d'utiliser un code. Pour l'ajouter aussi au site :

```
POST /orders/invitation
{ "code": "PYCON-ABCD2345", "customer_name": "Awa Koné", "customer_email": "awa@exemple.ci" }
```

En cas de succès (`200`), la commande est déjà `payé` et le billet part par email. **Ne pas appeler `/payments` ensuite.**

| Code | Cause |
|---|---|
| `400` | Code expiré ou épuisé, ou catégorie complète |
| `403` | Code réservé aux speakers : cette adresse n'en est pas une |
| `404` | Code inconnu ou désactivé |
| `409` | Un billet a déjà été envoyé à cette adresse avec ce code |
| `429` | Trop d'essais |

Afficher `detail` : le message est en français et prévu pour l'utilisateur.

### Espace speaker

La page `https://api.pycon.ci/espace-speaker/{jeton}` est fournie par l'API. Rien à développer. Pour en faire une version sur le site, avec le même jeton :

| Route | Rôle |
|---|---|
| `GET /espace-speaker/{jeton}/profile` | Lire le profil |
| `PUT /espace-speaker/{jeton}/profile` | `name`, `bio`, `social_links`, `presentation_url` |
| `POST /espace-speaker/{jeton}/photo` | Champ `file` (JPEG, PNG ou WebP, 5 Mo) |
| `POST /espace-speaker/{jeton}/presentation` | Champ `file` (PDF, PPTX, PPT ou ODP, 20 Mo) |

Le jeton donne accès au profil sans mot de passe : ne jamais l'afficher ni l'envoyer à un outil de statistiques.
