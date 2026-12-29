# API de la billetterie : référence complète

Ce document décrit **chaque route** de la billetterie : à quoi elle sert, qui peut l'appeler, ce qu'on lui envoie, ce qu'elle renvoie et les erreurs possibles.

- Pour le **parcours d'achat pas à pas** (dans quel ordre appeler les routes, avec un exemple React), voir [PAIEMENT_FRONT.md](PAIEMENT_FRONT.md).
- Pour **essayer les routes** dans le navigateur : `http://localhost:8000/docs` (Swagger).

---

## Sommaire

**0. Les bases** : URL, authentification, format des erreurs, statuts

**Site public (acheteurs)**
1. [`GET /tickets/categories`](#1-get-ticketscategories) : lister les billets en vente
2. [`POST /orders`](#2-post-orders) : créer une commande
3. [`POST /payments`](#3-post-payments) : démarrer le paiement
4. [`GET /payments/{reference}`](#4-get-paymentsreference) : connaître le résultat du paiement
5. [`GET /orders/{order_id}`](#5-get-ordersorder_id) : revoir une commande (compte connecté)

**Espace « Mes billets » (compte connecté)**
6. [`GET /orders/me`](#6-get-ordersme) : mes commandes et mes billets
7. [`GET /orders/me/{order_id}/tickets.pdf`](#7-get-ordersmeorder_idticketspdf) : télécharger mes billets

**Contrôle à l'entrée (staff)**
8. [`POST /tickets/{qr_code}/verify`](#8-post-ticketsqr_codeverify) : scanner un billet

**Back-office (admin)**
9. [`POST /tickets/categories`](#9-post-ticketscategories) : créer une catégorie
10. [`PUT /tickets/categories/{category_id}`](#10-put-ticketscategoriescategory_id) : modifier une catégorie
11. [`GET /admin/orders`](#11-get-adminorders) : lister les commandes
12. [`GET /admin/orders/{order_id}/tickets.pdf`](#12-get-adminordersorder_idticketspdf) : télécharger les billets
13. [`POST /admin/orders/{order_id}/resend-tickets`](#13-post-adminordersorder_idresend-tickets) : renvoyer les billets
14. [`GET /admin/tickets`](#14-get-admintickets) : lister les billets
15. [`PATCH /admin/tickets/{ticket_id}`](#15-patch-adminticketsticket_id) : changer le statut d'un billet

**Réservé à SasPay**
16. [`POST /payments/webhook/saspay`](#16-post-paymentswebhooksaspay) : ne jamais l'appeler depuis le front

---

## 0. Les bases

### URL

| Environnement | URL de base |
|---|---|
| Local | `http://localhost:8000` |

Les routes s'ajoutent directement à cette URL, sans préfixe `/api` : `http://localhost:8000/tickets/categories`.

### Authentification

Certaines routes demandent d'être connecté. On se connecte avec les routes `/auth` (voir le README), qui renvoient un `access_token`. On l'envoie ensuite dans l'en-tête :

```
Authorization: Bearer <access_token>
```

| Niveau d'accès | Signification |
|---|---|
| **Public** | Pas besoin d'en-tête `Authorization`. |
| **Connexion facultative** | Fonctionne sans compte. Avec un token valide, la commande est rattachée au compte. Un token expiré ou faux est ignoré, sans erreur. |
| **Connecté** | Token obligatoire. Sans token : `Not authenticated` (code `401`, ou `403` sur les anciennes versions de FastAPI) ; token expiré : `401`. |
| **Staff** / **Admin** | Token d'un compte qui a ce rôle. Sinon : `403 Insufficient privileges`. |

### Format des erreurs

Erreur « métier » (règle non respectée) :

```json
{ "detail": "Quantité dépasse le quota disponible" }
```

Erreur `422` (champ manquant ou invalide), avec la liste des champs fautifs :

```json
{
  "detail": [
    {
      "loc": ["body", "customer_email"],
      "msg": "value is not a valid email address: An email address must have an @-sign.",
      "type": "value_error"
    }
  ]
}
```

`loc` donne le champ concerné : utilise-le pour afficher l'erreur sous le bon champ du formulaire.

### Les statuts, en un coup d'œil

Les statuts de commande et de billet sont renvoyés **en français**, avec les accents. Les statuts de paiement sont en anglais.

**Commande** (`order.status`)

| Valeur | Signification |
|---|---|
| `en_attente` | Créée, pas encore payée. Les places sont bloquées. |
| `payé` | Payée : les billets existent et ont été envoyés par email. |
| `échoué` | Le paiement a échoué. Les places sont libérées. |
| `annulé` | Annulée. Les places sont libérées. |

**Paiement** (`payment.status`)

| Valeur | Signification |
|---|---|
| `pending` | En attente : le client n'a pas encore payé, ou la confirmation n'est pas arrivée. |
| `processing` | En cours de traitement chez l'opérateur. |
| `completed` | Réussi. |
| `failed` | Échoué. |
| `cancelled` | Abandonné par le client ou lien expiré. |
| `refunded` | Remboursé. |

**Billet** (`ticket.status`)

| Valeur | Signification |
|---|---|
| `valide` | Utilisable à l'entrée. |
| `utilisé` | Déjà scanné à l'entrée. |
| `annulé` | Annulé par un admin, refusé à l'entrée. |

### Les montants

Les prix sont en **francs CFA (XOF)**, sans centimes. Ils arrivent en nombre décimal (`15000.0`) : affiche-les « 15 000 FCFA ».

---

# Site public (acheteurs)

## 1. `GET /tickets/categories`

**À quoi ça sert :** afficher les types de billets en vente, avec leur prix et les places restantes.

**Accès :** public.

**Paramètres :** aucun.

**Exemple :**

```js
const res = await fetch(`${API_URL}/tickets/categories`);
const categories = await res.json();
```

**Réponse `200`** : une liste, éventuellement vide.

```json
[
  {
    "id": 1,
    "name": "Standard",
    "price": 15000.0,
    "currency": "XOF",
    "quota": 300,
    "sale_start": "2027-01-15",
    "sale_end": "2027-05-10",
    "remaining_quota": 212,
    "sold": 80
  }
]
```

| Champ | Type | Signification |
|---|---|---|
| `id` | entier | Identifiant, à envoyer dans `POST /orders` |
| `name` | texte | Nom à afficher (« Standard », « Étudiant »…) |
| `price` | nombre | Prix d'**un** billet, en XOF |
| `currency` | texte | Toujours `XOF` |
| `quota` | entier | Nombre total de places de la catégorie |
| `sale_start` | date ou `null` | Premier jour de vente (`AAAA-MM-JJ`) ; `null` = pas de date d'ouverture |
| `sale_end` | date ou `null` | Dernier jour de vente, inclus ; `null` = pas de date de clôture |
| `remaining_quota` | entier | **Places encore disponibles.** C'est le chiffre à afficher. |
| `sold` | entier | Billets déjà émis (payés). Statistique, pas besoin de l'afficher. |

**Côté front :**
- `remaining_quota` vaut `0` : affiche « Complet » et désactive l'achat.
- Aujourd'hui est avant `sale_start` : affiche « Vente à partir du JJ/MM/AAAA ».
- Aujourd'hui est après `sale_end` : affiche « Vente terminée ».
- Limite le choix de quantité à `remaining_quota`.

**Erreurs :** aucune en usage normal.

---

## 2. `POST /orders`

**À quoi ça sert :** enregistrer l'achat (« Awa veut 2 billets Standard ») et bloquer les places. Ça ne fait pas encore payer : c'est l'étape suivante.

**Accès :** connexion facultative. Avec un token valide, la commande est rattachée au compte et pourra être revue avec `GET /orders/{id}`.

**Corps de la requête :**

| Champ | Type | Obligatoire | Règles |
|---|---|---|---|
| `ticket_category_id` | entier | oui | `id` d'une catégorie de `GET /tickets/categories` |
| `quantity` | entier | oui | 1 ou plus, au plus `remaining_quota` |
| `customer_name` | texte | oui | 255 caractères au plus. Nom imprimé sur les billets. |
| `customer_email` | email | oui | Adresse valide. **Les billets y sont envoyés.** |
| `customer_phone` | texte | oui | 32 caractères au plus, par exemple `+2250700000000` |

N'envoie pas `user_id` : il est ignoré, le backend le prend dans le token.

**Exemple :**

```js
const res = await fetch(`${API_URL}/orders`, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    ...(accessToken && { Authorization: `Bearer ${accessToken}` }),
  },
  body: JSON.stringify({
    ticket_category_id: 1,
    quantity: 2,
    customer_name: "Awa Koné",
    customer_email: "awa@example.com",
    customer_phone: "+2250700000000",
  }),
});
```

**Réponse `200` :**

```json
{
  "id": 42,
  "user_id": null,
  "ticket_category_id": 1,
  "quantity": 2,
  "total_amount": 30000.0,
  "status": "en_attente",
  "payment_reference": null,
  "created_at": "2027-02-03T10:15:00Z"
}
```

| Champ | Signification |
|---|---|
| `id` | **Numéro de commande**, à envoyer à `POST /payments` |
| `user_id` | Compte rattaché, ou `null` pour un achat sans compte |
| `total_amount` | Prix total = prix unitaire × quantité. Calculé par le backend : le front ne l'envoie jamais. |
| `status` | `en_attente` juste après la création |
| `payment_reference` | `null` tant qu'aucun paiement n'est démarré |

**Erreurs :**

| Code | `detail` | Quand | Message conseillé |
|---|---|---|---|
| `400` | `Quantité dépasse le quota disponible` | Plus assez de places | « Il ne reste que N places. » Recharge `GET /tickets/categories`. |
| `400` | `La vente de cette catégorie ouvre le 15/01/2027` | Avant `sale_start` | Afficher le message |
| `400` | `La vente de cette catégorie est terminée` | Après `sale_end` | Afficher le message |
| `404` | `Catégorie de billet introuvable` | Mauvais `ticket_category_id` | Recharger la page |
| `422` | (liste) | Champ manquant ou invalide (email, quantité 0…) | Message sous le champ indiqué par `loc` |

**Bon à savoir :** une commande `en_attente` bloque ses places. Ne crée la commande qu'au clic sur « Payer », pas à chaque changement de quantité.

---

## 3. `POST /payments`

**À quoi ça sert :** obtenir le lien de la page de paiement SasPay pour une commande.

**Accès :** public. 10 appels par minute au plus.

**Corps de la requête :**

| Champ | Type | Obligatoire | Signification |
|---|---|---|---|
| `order_id` | entier | oui | `id` renvoyé par `POST /orders` |
| `success_url` | texte (URL) | oui | Page de ton site où revient le client après un paiement réussi |
| `cancel_url` | texte (URL) | non | Encore accepté, mais **inutilisé** : SasPay ne renvoie pas le client après un échec ou un abandon |

Le backend ajoute lui-même `?reference=...` à `success_url` : ne l'ajoute pas.

**Exemple :**

```js
const res = await fetch(`${API_URL}/payments`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    order_id: 42,
    success_url: `${window.location.origin}/paiement/succes`,
  }),
});
const payment = await res.json();
localStorage.setItem("pyconci_last_payment", payment.reference); // avant de rediriger
window.location.href = payment.checkout_url;
```

**Réponse `200` :**

```json
{
  "reference": "PYCONCI-42-8F3A1C9B2E",
  "status": "pending",
  "amount": 30000.0,
  "currency": "XOF",
  "order_id": 42,
  "order_status": "en_attente",
  "checkout_url": "https://pay.saspay.me/checkout/..."
}
```

| Champ | Signification |
|---|---|
| `reference` | Identifiant de ce paiement. **Garde-le** (`localStorage`) : il sert à `GET /payments/{reference}`. |
| `status` | Toujours `pending` à ce stade |
| `checkout_url` | **Redirige le client ici.** Valable 15 minutes. |
| `order_id`, `order_status` | La commande concernée et son état |

**On peut rappeler cette route** pour la même commande tant qu'elle est `en_attente`, par exemple après l'expiration du lien. Chaque appel crée une nouvelle `reference` : désactive le bouton « Payer » après le premier clic.

**Erreurs :**

| Code | `detail` | Quand | Que faire |
|---|---|---|---|
| `400` | `Commande introuvable ou déjà traitée` | Mauvais `order_id`, ou commande déjà `payé` / `échoué` / `annulé` | Une commande close ne se repaie pas : en créer une nouvelle |
| `422` | (liste) | `success_url` manquant | Bug front, à corriger |
| `429` | — | Plus de 10 appels par minute | « Patientez un instant. » |
| `502` | `Le service de paiement est indisponible, réessayez` | SasPay ne répond pas (ou backend sans clé SasPay) | Bouton « Réessayer » ; la commande reste valable |

---

## 4. `GET /payments/{reference}`

**À quoi ça sert :** savoir si le client a payé. C'est **la seule source fiable** du résultat : ne te fie jamais à l'adresse de retour (succès ou échec).

**Accès :** public. 30 appels par minute au plus.

**Paramètre dans l'URL :**

| Paramètre | Signification |
|---|---|
| `reference` | La référence reçue de `POST /payments`, ou lue dans `?reference=` au retour de SasPay |

**Exemple :**

```js
const reference = new URLSearchParams(location.search).get("reference");
const res = await fetch(`${API_URL}/payments/${encodeURIComponent(reference)}`);
const payment = await res.json();
```

**Réponse `200` :**

```json
{
  "reference": "PYCONCI-42-8F3A1C9B2E",
  "status": "completed",
  "amount": 30000.0,
  "currency": "XOF",
  "order_id": 42,
  "order_status": "payé",
  "checkout_url": null
}
```

Les champs sont les mêmes que pour `POST /payments`, mais `checkout_url` vaut toujours `null` ici.

**Comment l'utiliser :** appelle la route toutes les 3 secondes tant que `status` vaut `pending` ou `processing`, pendant 2 minutes au plus. Tant que le paiement est en attente, chaque appel fait vérifier le statut chez SasPay.

| `status` | Que faire |
|---|---|
| `pending`, `processing` | Continuer d'attendre : « Confirmation en cours… » |
| `completed` | Succès : « Vos billets ont été envoyés à votre email. » |
| `failed`, `cancelled` | Échec : si `order_status` vaut `en_attente`, proposer « Réessayer » (`POST /payments`, même `order_id`) ; sinon, refaire une commande |
| `refunded` | « Paiement remboursé. » |

**Erreurs :**

| Code | `detail` | Quand |
|---|---|---|
| `404` | `Paiement introuvable` | Référence fausse ou tronquée |
| `429` | — | Plus de 30 appels par minute : espacer les appels |

---

## 5. `GET /orders/{order_id}`

**À quoi ça sert :** revoir une commande depuis un compte connecté.

**Accès :** connecté. Seul le **propriétaire** de la commande, ou un compte staff ou admin, peut la voir. Le propriétaire est le compte qui a passé la commande ; pour une commande passée sans compte, c'est le compte qui a la même adresse email.

**Paramètre dans l'URL :** `order_id`, l'`id` de la commande.

**Exemple :**

```js
const res = await fetch(`${API_URL}/orders/42`, {
  headers: { Authorization: `Bearer ${accessToken}` },
});
```

**Réponse `200` :** le même objet que `POST /orders`, avec le `status` à jour (`en_attente`, `payé`, `échoué` ou `annulé`) et la dernière `payment_reference`.

**Erreurs :**

| Code | `detail` | Quand |
|---|---|---|
| `401` | — | Pas de token, ou token expiré |
| `403` | `Accès refusé` | La commande appartient à quelqu'un d'autre |
| `404` | `Commande introuvable` | Mauvais `id` |

Pour une page « Mes billets », utilise plutôt la route 6 : elle renvoie toutes les commandes du compte d'un coup.

---

# Espace « Mes billets » (compte connecté)

Ces deux routes servent à construire une page « Mes billets » sur le site.

**Quelles commandes sont « à moi » ?**
- celles passées en étant connecté à mon compte ;
- celles passées **sans compte** avec la même adresse email que mon compte, majuscules et minuscules confondues. Un client qui achète d'abord sans compte, puis crée son compte, retrouve donc ses billets.

C'est sûr, car on ne peut se connecter qu'avec un code reçu à cette adresse email, et l'email d'un compte ne peut pas être modifié.

## 6. `GET /orders/me`

**À quoi ça sert :** lister mes commandes avec leurs billets.

**Accès :** connecté (n'importe quel rôle).

**Paramètres :** aucun. Les commandes arrivent de la plus récente à la plus ancienne.

**Exemple :**

```js
const res = await fetch(`${API_URL}/orders/me`, {
  headers: { Authorization: `Bearer ${accessToken}` },
});
const orders = await res.json();
```

**Réponse `200`** : une liste, vide si le compte n'a rien acheté.

```json
[
  {
    "id": 42,
    "ticket_category_id": 1,
    "category_name": "Standard",
    "quantity": 2,
    "total_amount": 30000.0,
    "currency": "XOF",
    "status": "payé",
    "payment_reference": "PYCONCI-42-8F3A1C9B2E",
    "created_at": "2027-02-03T10:15:00Z",
    "tickets": [
      { "id": 17, "qr_code": "3f2b8c1e-5a7d-4c2b-9e1f-0a6b2d4c8e9f", "status": "valide", "issued_at": "2027-02-03T10:16:02Z" },
      { "id": 18, "qr_code": "9a1c3e5f-2b4d-4f6a-8c0e-1d3f5a7b9c2e", "status": "valide", "issued_at": "2027-02-03T10:16:02Z" }
    ]
  }
]
```

| Champ | Signification |
|---|---|
| `id` | Numéro de commande |
| `category_name` | Nom du type de billet, prêt à afficher |
| `status` | `en_attente`, `payé`, `échoué` ou `annulé` |
| `tickets` | Les billets de la commande. **Vide tant que la commande n'est pas payée.** |
| `tickets[].qr_code` | Le contenu du QR code. Pour l'afficher en image, passe ce texte à une bibliothèque QR (par exemple `qrcode.react`). |
| `tickets[].status` | `valide`, `utilisé` (déjà scanné) ou `annulé` |

**Côté front :**

| `status` de la commande | Que proposer |
|---|---|
| `payé` | Afficher les billets (QR code + statut) et un bouton « Télécharger le PDF » (route 7) |
| `en_attente` | « Paiement non terminé » et un bouton « Payer » : `POST /payments` avec cet `id` (voir [PAIEMENT_FRONT.md](PAIEMENT_FRONT.md)) |
| `échoué`, `annulé` | Afficher en grisé, ou masquer |

Un billet `annulé` doit apparaître barré : il sera refusé à l'entrée.

**Erreurs :** `401` (ou `403` sur les anciennes versions de FastAPI) sans token ou avec un token expiré.

---

## 7. `GET /orders/me/{order_id}/tickets.pdf`

**À quoi ça sert :** télécharger le PDF de mes billets, le même que celui reçu par email. Les billets annulés n'y figurent pas.

**Accès :** connecté, propriétaire de la commande.

**Paramètre dans l'URL :** `order_id`, l'`id` d'une commande de la route 6.

**Réponse `200` :** un fichier PDF, pas du JSON. Le token doit partir dans l'en-tête, donc un simple lien `<a href>` ne suffit pas :

```js
const res = await fetch(`${API_URL}/orders/me/${orderId}/tickets.pdf`, {
  headers: { Authorization: `Bearer ${accessToken}` },
});
if (!res.ok) throw new Error((await res.json()).detail);
const url = URL.createObjectURL(await res.blob());
const a = Object.assign(document.createElement("a"), { href: url, download: `billets-${orderId}.pdf` });
a.click();
URL.revokeObjectURL(url);
```

**Erreurs :**

| Code | `detail` | Quand |
|---|---|---|
| `401` | — | Pas connecté |
| `404` | `Commande introuvable` | Mauvais `id`, **ou commande de quelqu'un d'autre** (même réponse, pour ne rien révéler) |
| `400` | `Cette commande n'a aucun billet à télécharger` | Commande pas encore payée, ou tous ses billets annulés |

---

# Contrôle à l'entrée (staff)

## 8. `POST /tickets/{qr_code}/verify`

**À quoi ça sert :** scanner un billet à l'entrée de l'événement.

> ⚠️ **Cette route consomme le billet.** Un billet `valide` passe à `utilisé` dès le premier appel. Ne l'appelle **que** pour un vrai passage à l'entrée. Elle n'accepte que `POST` : un `GET` reçoit `405`, ce qui évite qu'un lien ouvert ou un préchargement du navigateur grille un billet.

**Accès :** staff ou admin.

**Paramètre dans l'URL :** `qr_code`, le texte contenu dans le QR code du billet (une suite comme `3f2b8c1e-...`, aussi imprimée en clair sur le PDF).

**Corps :** aucun.

**Exemple :**

```js
const res = await fetch(`${API_URL}/tickets/${encodeURIComponent(scannedCode)}/verify`, {
  method: "POST",
  headers: { Authorization: `Bearer ${staffToken}` },
});
const result = await res.json();
```

**Réponse `200` :**

```json
{
  "ticket_id": 17,
  "status": "utilisé",
  "order_id": 42,
  "valid": true,
  "message": "Billet validé avec succès",
  "customer_name": "Awa Koné",
  "category_name": "Standard",
  "note": null
}
```

| Champ | Signification |
|---|---|
| `valid` | **`true` = laisser entrer.** `false` = billet déjà utilisé ou annulé. |
| `message` | `Billet validé avec succès` ou `Billet invalide ou déjà utilisé` |
| `status` | Statut du billet **après** le scan |
| `customer_name`, `category_name` | Pour vérifier que le billet est bien celui de la personne |
| `note` | Remarque laissée par un admin, s'il y en a une |

Pour un billet scanné une deuxième fois, la réponse est aussi `200`, avec `valid: false` et `status: "utilisé"`. Affiche alors un écran rouge bien visible.

**Erreurs :**

| Code | `detail` | Quand |
|---|---|---|
| `401` | — | Pas connecté |
| `403` | `Insufficient privileges` | Le compte n'est ni staff ni admin |
| `404` | `Billet introuvable` | Code inconnu (faux billet, ou QR mal lu) |
| `405` | `Method Not Allowed` | Appel en `GET` au lieu de `POST` |

---

# Back-office (admin)

Toutes ces routes demandent un token **admin**, sauf `GET /admin/tickets` qui accepte aussi le staff. Sans le bon rôle : `403 Insufficient privileges`.

## 9. `POST /tickets/categories`

**À quoi ça sert :** créer un type de billet.

**Corps de la requête :**

| Champ | Type | Obligatoire | Règles |
|---|---|---|---|
| `name` | texte | oui | 1 à 150 caractères |
| `price` | nombre | oui | 200 XOF minimum, imposé par SasPay. 0 est accepté, mais une commande gratuite ne peut pas encore être finalisée |
| `currency` | texte | non | `XOF` par défaut |
| `quota` | entier | oui | 1 ou plus : nombre total de places |
| `sale_start` | date | non | `AAAA-MM-JJ` ; absent = vente ouverte tout de suite |
| `sale_end` | date | non | `AAAA-MM-JJ`, inclus ; absent = pas de clôture |

```json
{ "name": "Étudiant", "price": 5000, "quota": 100, "sale_start": "2027-01-15", "sale_end": "2027-05-10" }
```

**Réponse `201` :**

```json
{ "id": 2, "name": "Étudiant", "price": 5000.0, "currency": "XOF", "quota": 100, "sale_start": "2027-01-15", "sale_end": "2027-05-10" }
```

**Erreurs :** `400 La fin de la vente doit être après son ouverture` ; `422` pour un prix négatif, un quota à 0 ou un nom vide.

---

## 10. `PUT /tickets/categories/{category_id}`

**À quoi ça sert :** modifier une catégorie. **N'envoie que les champs à changer** : les autres restent tels quels.

**Corps :** les mêmes champs que pour la création, tous facultatifs.

```json
{ "quota": 350 }
```

**Réponse `200` :** la catégorie complète après modification, comme à la création.

**Erreurs :**

| Code | `detail` | Quand |
|---|---|---|
| `400` | `Le quota ne peut pas être inférieur aux N places déjà réservées` | Baisse du quota sous les places déjà prises |
| `400` | `La fin de la vente doit être après son ouverture` | Dates incohérentes |
| `404` | `Catégorie non trouvée` | Mauvais `id` |

---

## 11. `GET /admin/orders`

**À quoi ça sert :** la liste des commandes, avec recherche et filtres.

**Paramètres d'URL (tous facultatifs) :**

| Paramètre | Signification | Exemple |
|---|---|---|
| `q` | Cherche dans le nom, l'email, le téléphone ou la référence de paiement | `q=kone` |
| `status` | `en_attente`, `payé`, `échoué` ou `annulé` | `status=payé` |
| `category_id` | Une seule catégorie | `category_id=1` |
| `page` | Numéro de page, à partir de 1 | `page=2` |
| `page_size` | Lignes par page, de 1 à 200 (20 par défaut) | `page_size=50` |

```js
const params = new URLSearchParams({ q: "kone", status: "payé", page: 1 });
const res = await fetch(`${API_URL}/admin/orders?${params}`, {
  headers: { Authorization: `Bearer ${adminToken}` },
});
```

**Réponse `200`** : `items` contient la page demandée, `total` le nombre total de résultats (pour la pagination).

```json
{
  "items": [
    {
      "id": 42,
      "customer_name": "Awa Koné",
      "customer_email": "awa@example.com",
      "customer_phone": "+2250700000000",
      "ticket_category_id": 1,
      "category_name": "Standard",
      "quantity": 2,
      "total_amount": 30000.0,
      "status": "payé",
      "payment_reference": "PYCONCI-42-8F3A1C9B2E",
      "payment_status": "completed",
      "payment_method": "unknown",
      "tickets_count": 2,
      "created_at": "2027-02-03T10:15:00Z"
    }
  ],
  "total": 1
}
```

Les commandes arrivent de la plus récente à la plus ancienne. `payment_status` et `payment_method` décrivent la dernière tentative de paiement, ou valent `null` s'il n'y en a pas eu. `payment_method` vaut pour l'instant toujours `unknown`.

---

## 12. `GET /admin/orders/{order_id}/tickets.pdf`

**À quoi ça sert :** télécharger le PDF des billets d'une commande, c'est-à-dire le même PDF que celui reçu par le client. Les billets annulés n'y figurent pas.

**Réponse `200` :** un fichier PDF, pas du JSON. Avec `fetch`, le token doit partir dans l'en-tête, donc un simple lien `<a href>` ne suffit pas :

```js
const res = await fetch(`${API_URL}/admin/orders/42/tickets.pdf`, {
  headers: { Authorization: `Bearer ${adminToken}` },
});
const url = URL.createObjectURL(await res.blob());
const a = Object.assign(document.createElement("a"), { href: url, download: "billets-42.pdf" });
a.click();
URL.revokeObjectURL(url);
```

**Erreurs :** `404 Commande introuvable` ; `400 Cette commande n'a aucun billet à remettre` (commande non payée, ou tous ses billets annulés).

---

## 13. `POST /admin/orders/{order_id}/resend-tickets`

**À quoi ça sert :** renvoyer l'email des billets au client, par exemple s'il l'a perdu ou l'a reçu dans ses spams.

**Corps :** aucun.

**Réponse `202` :**

```json
{ "detail": "Billets renvoyés à awa@example.com" }
```

L'email part en arrière-plan, quelques secondes après la réponse.

**Erreurs :** les mêmes que la route 12.

---

## 14. `GET /admin/tickets`

**À quoi ça sert :** la liste des billets émis.

**Accès :** admin ou staff.

**Paramètres d'URL (tous facultatifs) :**

| Paramètre | Signification |
|---|---|
| `q` | Cherche dans le nom ou l'email du client, ou dans le code du billet |
| `status` | `valide`, `utilisé` ou `annulé` |
| `page`, `page_size` | Pagination, comme pour la route 11 |

**Réponse `200` :**

```json
{
  "items": [
    {
      "id": 17,
      "qr_code": "3f2b8c1e-5a7d-4c2b-9e1f-0a6b2d4c8e9f",
      "status": "valide",
      "issued_at": "2027-02-03T10:16:02Z",
      "note": null,
      "order_id": 42,
      "customer_name": "Awa Koné",
      "customer_email": "awa@example.com",
      "category_name": "Standard"
    }
  ],
  "total": 1
}
```

---

## 15. `PATCH /admin/tickets/{ticket_id}`

**À quoi ça sert :** annuler un billet, ou le remettre `valide` après un scan par erreur. On peut y joindre une note.

**Corps :**

| Champ | Type | Obligatoire | Valeurs |
|---|---|---|---|
| `status` | texte | oui | `valide`, `utilisé` ou `annulé` |
| `note` | texte | non | Remarque visible du staff au scan ; absente = note inchangée |

```json
{ "status": "annulé", "note": "Doublon, remboursé le 04/02" }
```

**Réponse `200` :** le billet modifié, au même format qu'une ligne de la route 14.

**Erreurs :** `404 Billet introuvable` ; `422` pour un statut qui n'est pas dans la liste.

---

# Réservé à SasPay

## 16. `POST /payments/webhook/saspay`

**Ne jamais appeler cette route depuis le front.** C'est SasPay qui l'appelle pour prévenir le backend d'un changement de statut. Sans signature SasPay valide, rien n'est traité : elle répond `401` à une transaction mal signée, et `200` avec `"ignored": true` à un simple contrôle de l'adresse (SasPay en fait un avant de donner le secret). Le front obtient le même résultat avec `GET /payments/{reference}`.
