# Paiement des billets avec SasPay : guide pour le front-end

Ce guide explique comment brancher l'achat de billets sur l'API du backend. Tu n'as besoin d'aucune connaissance de SasPay : le backend s'occupe de tout ce qui le concerne.

- **URL de l'API en production :** `https://api.pycon.ci` (`https://pycon.ci` est le site, pas l'API)
- **URL de l'API en local :** `http://localhost:8000` (pas de préfixe `/api`)
- **Documentation interactive :** `http://localhost:8000/docs` (Swagger), pour essayer chaque route
- **Format :** JSON partout, en-tête `Content-Type: application/json`
- **Référence de chaque route** (champs, réponses, erreurs) : [BILLETTERIE_API.md](BILLETTERIE_API.md)

### Si ton code marchait déjà avec GeniusPay

Les routes et les réponses sont les mêmes. Quatre choses changent :

| Avant | Maintenant | À faire |
|---|---|---|
| `error_url` dans `POST /payments` | N'existe plus | Le retirer |
| `cancel_url` obligatoire | Accepté mais sans effet | Le retirer, **mais seulement quand l'API que tu appelles est passée à SasPay** : l'ancienne version le refuse s'il manque (`422`). Pour vérifier, `/docs` doit afficher `/payments/webhook/saspay`. |
| Le client revenait aussi après un échec | Il ne revient **qu'après un paiement réussi** | Proposer de reprendre le paiement depuis la billetterie (section 7) |
| Adresse de la page de paiement GeniusPay | Adresse SasPay, différente en test et en production | Suivre `checkout_url` tel quel, sans jamais écrire le domaine en dur |

---

## 1. Les 3 règles à retenir

1. **Le front ne parle jamais à SasPay.** Il parle au backend, qui lui donne un lien. Le front redirige le client vers ce lien, et c'est tout.
2. **Arriver sur la page « succès » ne veut pas dire que le client a payé.** N'importe qui peut taper cette adresse dans son navigateur. Seule la réponse de `GET /payments/{reference}` dit si le paiement est réussi.
3. **Les billets partent par email.** Une fois le paiement confirmé, le client les reçoit en PDF, avec un QR code par billet. Un client connecté les retrouve aussi avec `GET /orders/me` (voir [BILLETTERIE_API.md](BILLETTERIE_API.md)).

---

## 2. Le vocabulaire

| Mot | Ce que c'est |
|---|---|
| **Catégorie** | Un type de billet (Standard, Étudiant…) avec un prix et un nombre de places. |
| **Commande** (`order`) | « Awa veut 2 billets Standard. » Elle bloque les places tant qu'elle est en attente. Elle a un `id`. |
| **Tentative de paiement** | Un essai de paiement pour une commande. Une commande peut en avoir plusieurs, par exemple si le client a fermé la page de paiement puis réessayé. |
| **`reference`** | L'identifiant d'une tentative, par exemple `PYCONCI-42-8F3A1C9B2E`. C'est lui qui sert à demander le résultat. |
| **`checkout_url`** | L'adresse de la page de paiement SasPay. Elle est valable **15 minutes**. |

---

## 3. Les pages à prévoir côté front

| Page | Rôle |
|---|---|
| **Billetterie** | Affiche les catégories, avec le formulaire (quantité, nom, email, téléphone) et le bouton « Payer ». |
| **Retour de paiement** | La page où SasPay renvoie le client. Elle demande le résultat au backend et l'affiche. |

> ⚠️ **SasPay ne renvoie le client sur ton site qu'après un paiement réussi.** S'il échoue, il peut réessayer sur la page SasPay. S'il abandonne, il ferme l'onglet ou revient en arrière, sans passer par ta page de retour. Prévois donc, sur la billetterie, un rappel « Vous avez un paiement en cours » quand une référence est encore dans le `localStorage` (section 7).

---

## 4. Le parcours, étape par étape

```
 Client            Front                        Backend                    SasPay
   │  remplit  ──▶  │                              │                          │
   │                │ ① GET /tickets/categories ─▶ │                          │
   │                │ ② POST /orders ────────────▶ │                          │
   │                │ ◀───────────── { id: 42 } ── │                          │
   │                │ ③ POST /payments ──────────▶ │ ── crée le paiement ───▶ │
   │                │ ◀── { reference,             │                          │
   │                │       checkout_url } ─────── │                          │
   │ ◀─ ④ redirection vers checkout_url ─────────────────────────────────────▶ │ paie
   │ ◀─────────── ⑤ retour sur /paiement/succes?reference=PYCONCI-42-... ──── │
   │                │ ⑥ GET /payments/{reference}  │ ── vérifie ────────────▶ │
   │                │    (toutes les 3 s) ───────▶ │                          │
   │                │ ◀── { status: "completed" }  │ ── email avec billets    │
```

### ① Afficher les catégories : `GET /tickets/categories`

```js
const res = await fetch(`${API_URL}/tickets/categories`);
const categories = await res.json();
```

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

- Affiche `remaining_quota`, le nombre de places encore disponibles. Si c'est `0`, désactive l'achat.
- Si la date du jour est hors de `sale_start` / `sale_end`, affiche « Vente pas encore ouverte » ou « Vente terminée ».
- Le prix est en francs CFA (XOF), sans centimes : `15000` s'affiche « 15 000 FCFA ».
- **Le client paie exactement ce prix.** Les frais SasPay sont à la charge de PyCon : n'affiche pas de frais en plus.
- Ne mets jamais un prix en dur : l'admin peut le changer à tout moment. Pour le récapitulatif, affiche `total_amount`, renvoyé par `POST /orders`.

### ② Créer la commande : `POST /orders`

```js
const res = await fetch(`${API_URL}/orders`, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    // Facultatif : si le client est connecté, la commande est rattachée à son compte.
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
const order = await res.json();
```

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

- **On peut acheter sans compte.** L'en-tête `Authorization` est facultatif.
- **Vérifie bien l'email**, c'est là que partent les billets. Tu peux demander de le taper deux fois.
- Ne mets pas `user_id` dans le corps : le backend le déduit du compte connecté.

### ③ Démarrer le paiement : `POST /payments`

Appelle cette route juste après la création de la commande.

```js
const res = await fetch(`${API_URL}/payments`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    order_id: order.id,
    success_url: `${window.location.origin}/paiement/succes`,
  }),
});
const payment = await res.json();
```

```json
{
  "reference": "PYCONCI-42-8F3A1C9B2E",
  "status": "pending",
  "amount": 30000.0,
  "currency": "XOF",
  "order_id": 42,
  "order_status": "en_attente",
  "checkout_url": "https://..."
}
```

- `success_url` : où revient le client si le paiement a réussi. Donne l'adresse complète, avec `https://`.
- **N'ajoute pas toi-même `?reference=` :** le backend l'ajoute à `success_url`. Tes propres paramètres (par exemple `?lang=en`) sont conservés.
- `checkout_url` n'est renvoyé qu'ici : il ne réapparaît pas dans `GET /payments/{reference}`. Garde-le (étape ④).

### ④ Rediriger vers SasPay

```js
// Indispensable : après un abandon, le client revient sans la référence (section 7).
localStorage.setItem("pyconci_last_payment", payment.reference);
localStorage.setItem("pyconci_checkout_url", payment.checkout_url);
window.location.href = payment.checkout_url;
```

Le client choisit Mobile Money ou carte sur la page SasPay et paie. Si le paiement échoue (solde insuffisant, par exemple), il peut réessayer sur cette même page.

### ⑤ Le retour sur ton site

Après un paiement **réussi**, SasPay renvoie le client au bout de 3 secondes sur, par exemple :

```
https://pycon.ci/paiement/succes?reference=PYCONCI-42-8F3A1C9B2E
```

Lis la référence dans l'URL :

```js
const reference =
  new URLSearchParams(window.location.search).get("reference") ??
  localStorage.getItem("pyconci_last_payment");
```

### ⑥ Demander le résultat : `GET /payments/{reference}`

```js
const res = await fetch(`${API_URL}/payments/${encodeURIComponent(reference)}`);
const payment = await res.json();
```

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

La confirmation peut prendre quelques secondes, surtout en Mobile Money, où le client valide sur son téléphone. Rappelle donc la route **toutes les 3 secondes** jusqu'à obtenir un statut final, pendant 2 minutes au plus.

---

## 5. Que faire selon le statut

| `status` | Final ? | Message à afficher | Action |
|---|---|---|---|
| `pending` | Non | « Nous attendons la confirmation de votre paiement… » avec un indicateur de chargement. C'est aussi le statut après un paiement échoué, tant que le client peut réessayer. | Continuer d'interroger |
| `processing` | Non | « Validez le paiement sur votre téléphone… » | Continuer d'interroger |
| `completed` | **Oui** | « Paiement confirmé ! Vos billets ont été envoyés par email. Pensez à vérifier vos spams. » | Arrêter, vider le `localStorage` |
| `failed` | **Oui** | « Le paiement n'a pas abouti. » | Bouton « Réessayer » (section 6) |
| `cancelled` | **Oui** | « Paiement annulé ou lien expiré. » | Bouton « Réessayer » (section 6) |
| `refunded` | **Oui** | « Ce paiement a été remboursé. » | Arrêter |

Si le statut est toujours en attente au bout de 2 minutes, affiche : « La confirmation prend plus de temps que prévu. Vous recevrez vos billets par email dès qu'elle arrive. » Tu peux ajouter un bouton « Vérifier à nouveau ». Le backend continue de suivre le paiement de son côté.

`order_status` donne l'état de la **commande** : `en_attente`, `payé`, `échoué` ou `annulé`. Il sert surtout à choisir le bouton à proposer (section 6).

---

## 6. Réessayer un paiement

| Situation | Que faire |
|---|---|
| `status` vaut `pending` | Le lien est encore valable : renvoyer le client vers le **même `checkout_url`**, gardé dans le `localStorage`. |
| `status` vaut `cancelled` ou `failed`, et `order_status` vaut `en_attente` | Rappeler `POST /payments` avec le **même `order_id`**. Tu obtiens une nouvelle `reference` et un nouveau `checkout_url`. |
| `order_status` vaut `échoué` ou `annulé` | La commande est close et ses places sont libérées : refaire une commande (`POST /orders`), puis un paiement. |

Ne crée pas de nouveau paiement tant que le précédent est `pending` : évite de laisser deux pages de paiement ouvertes pour la même commande : si le client paie sur les deux, il est débité deux fois mais ne reçoit qu'une seule série de billets (la seconde est à rembourser à la main).

---

## 7. Cas particuliers à gérer

| Cas | Solution |
|---|---|
| **Double clic sur « Payer »** | Désactive le bouton dès le premier clic : chaque appel à `POST /payments` crée une nouvelle tentative. |
| **Le client revient sans `?reference=`** (bouton retour, onglet fermé) | Utilise la référence gardée dans `localStorage` à l'étape ④. |
| **Le client rouvre la page de retour plus tard** | Aucun problème : `GET /payments/{reference}` renvoie toujours le dernier statut. |
| **Lien de paiement expiré** (plus de 15 minutes) | Le statut passe à `cancelled` et la commande à `échoué` : propose « Refaire une commande ». |
| **Le client quitte SasPay sans payer** | Il ne passe pas par ta page de retour. Sur la billetterie, si le `localStorage` contient une référence, propose de reprendre le paiement : voir `PendingPaymentBanner`, section 9. |
| **Erreur `502` sur `POST /payments`** | SasPay est momentanément indisponible : « Le paiement est indisponible, réessayez dans un instant. » La commande reste valable. |

---

## 8. Erreurs possibles

Les erreurs ont toujours la forme `{ "detail": "message" }`. Les erreurs `422` donnent une liste de champs.

| Route | Code | `detail` | Message à afficher |
|---|---|---|---|
| `POST /orders` | `400` | `Quantité dépasse le quota disponible` | « Il ne reste plus assez de places. » Recharge les catégories. |
| `POST /orders` | `400` | `La vente de cette catégorie ouvre le JJ/MM/AAAA` | Afficher le message tel quel |
| `POST /orders` | `400` | `La vente de cette catégorie est terminée` | Afficher le message tel quel |
| `POST /orders` | `404` | `Catégorie de billet introuvable` | Recharger la page |
| `POST /orders` | `422` | (liste des champs) | Indiquer le champ invalide, par exemple un email mal écrit |
| `POST /payments` | `400` | `Commande introuvable ou déjà traitée` | La commande est déjà payée ou close : vérifier son statut |
| `POST /payments` | `422` | (liste des champs) | Il manque `success_url` (bug front) |
| `POST /payments` | `429` | — | Plus de 10 essais par minute : « Patientez un instant. » |
| `POST /payments` | `502` | `Le service de paiement est indisponible, réessayez` | Bouton « Réessayer », avec le même `order_id` (ne pas recréer la commande) |
| `GET /payments/{ref}` | `404` | `Paiement introuvable` | Référence fausse ou incomplète : « Paiement introuvable. » |
| `GET /payments/{ref}` | `429` | — | Plus de 30 appels par minute : espacer les appels |

---

## 9. Exemples complets (React)

### Fonctions communes : `payment.js`

```jsx
export const API_URL = import.meta.env.VITE_API_URL; // ex. http://localhost:8000

async function post(path, body) {
  const res = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // detail est un texte, ou une liste de champs invalides pour une erreur 422.
    throw new Error(typeof data.detail === "string" ? data.detail : "Vérifiez les informations saisies.");
  }
  return data;
}

export const createOrder = (order) => post("/orders", order);

export async function goToPayment(orderId) {
  const payment = await post("/payments", {
    order_id: orderId,
    success_url: `${window.location.origin}/paiement/succes`,
  });
  localStorage.setItem("pyconci_last_payment", payment.reference);
  localStorage.setItem("pyconci_checkout_url", payment.checkout_url);
  window.location.href = payment.checkout_url;
}

export function forgetPayment() {
  localStorage.removeItem("pyconci_last_payment");
  localStorage.removeItem("pyconci_checkout_url");
}
```

### Formulaire d'achat

```jsx
import { useState } from "react";
import { createOrder, goToPayment } from "./payment";

export default function BuyForm({ category }) {
  const [order, setOrder] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); // empêche le double clic
    setError(null);
    try {
      let current = order;
      if (!current) {
        current = await createOrder({
          ticket_category_id: category.id,
          quantity: Number(form.get("quantity")),
          customer_name: form.get("name"),
          customer_email: form.get("email"),
          customer_phone: form.get("phone"),
        });
        // Si seul le paiement échoue (502), le prochain clic réutilise cette commande.
        setOrder(current);
      }
      await goToPayment(current.id);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  // Une fois la commande créée, ses informations ne peuvent plus changer : champs verrouillés.
  return (
    <form onSubmit={submit}>
      <fieldset disabled={busy || order !== null}>
        <input name="quantity" type="number" min="1" max={category.remaining_quota} defaultValue="1" required />
        <input name="name" placeholder="Nom complet" required />
        <input name="email" type="email" placeholder="Email (pour recevoir les billets)" required />
        <input name="phone" type="tel" placeholder="Téléphone" required />
      </fieldset>
      {error && <p role="alert">{error}</p>}
      <button disabled={busy}>{busy ? "Redirection…" : "Payer"}</button>
    </form>
  );
}
```

### Reprendre un paiement laissé en cours

À placer en haut de la billetterie. Le client y revient s'il a quitté SasPay sans payer.

```jsx
import { useEffect, useState } from "react";
import { API_URL, forgetPayment } from "./payment";

export default function PendingPaymentBanner() {
  const [visible, setVisible] = useState(false);
  const reference = localStorage.getItem("pyconci_last_payment");
  const checkoutUrl = localStorage.getItem("pyconci_checkout_url");

  useEffect(() => {
    if (!reference || !checkoutUrl) return;
    fetch(`${API_URL}/payments/${encodeURIComponent(reference)}`)
      .then((res) => (res.ok ? res.json() : null))
      .then((payment) => {
        if (!payment) return;
        if (payment.status === "pending") setVisible(true);
        else if (payment.status !== "processing") forgetPayment();
      })
      .catch(() => {}); // Erreur réseau : on n'affiche rien.
  }, [reference, checkoutUrl]);

  if (!visible) return null;
  return (
    <p>
      Vous avez un paiement en cours. <a href={checkoutUrl}>Reprendre le paiement</a>
    </p>
  );
}
```

### Page de retour : `/paiement/succes`

```jsx
import { useEffect, useState } from "react";
import { API_URL, forgetPayment, goToPayment } from "./payment";

const FINAL = ["completed", "failed", "cancelled", "refunded"];
const INTERVAL_MS = 3000;
const MAX_WAIT_MS = 2 * 60 * 1000;

export default function PaymentReturn() {
  const reference =
    new URLSearchParams(window.location.search).get("reference") ??
    localStorage.getItem("pyconci_last_payment");

  const [payment, setPayment] = useState(null);
  const [error, setError] = useState(null);
  const [timedOut, setTimedOut] = useState(false);

  useEffect(() => {
    if (!reference) return;
    let stopped = false;
    const startedAt = Date.now();

    async function check() {
      try {
        const res = await fetch(`${API_URL}/payments/${encodeURIComponent(reference)}`);
        if (res.status === 404) return setError("Paiement introuvable.");
        if (!res.ok) throw new Error(res.status);
        const data = await res.json();
        if (stopped) return;
        setPayment(data);
        if (FINAL.includes(data.status)) {
          forgetPayment();
          return;
        }
      } catch {
        // Erreur réseau passagère : on réessaie au prochain tour.
      }
      if (Date.now() - startedAt > MAX_WAIT_MS) return setTimedOut(true);
      if (!stopped) setTimeout(check, INTERVAL_MS);
    }

    check();
    return () => { stopped = true; };
  }, [reference]);

  async function retry() {
    try {
      await goToPayment(payment.order_id);
    } catch (err) {
      setError(err.message);
    }
  }

  if (!reference) return <p>Aucun paiement en cours.</p>;
  if (error) return <p>{error}</p>;
  if (!payment || ["pending", "processing"].includes(payment.status)) {
    return timedOut
      ? <p>La confirmation prend plus de temps que prévu. Vous recevrez vos billets par email dès qu'elle arrive.</p>
      : <p>Nous attendons la confirmation de votre paiement…</p>;
  }
  if (payment.status === "completed") {
    return <p>Paiement confirmé ! Vos billets ont été envoyés par email. Pensez à vérifier vos spams.</p>;
  }
  if (payment.status === "refunded") return <p>Ce paiement a été remboursé.</p>;

  // failed ou cancelled
  return (
    <div>
      <p>Le paiement n'a pas abouti.</p>
      {payment.order_status === "en_attente"
        ? <button onClick={retry}>Réessayer le paiement</button>
        : <a href="/billetterie">Refaire une commande</a>}
    </div>
  );
}
```

---

## 10. Tester en local

- **Sans clé SasPay**, le backend peut tourner en **mode simulation** (`SASPAY_SIMULATION=true`, voir le README). `checkout_url` mène alors à une fausse page de paiement avec trois boutons. Comme chez SasPay, seul « Paiement réussi » renvoie sur ton site ; « échoué » laisse réessayer sur place, « abandonné » ne renvoie nulle part. Le statut, les billets et l'email sont les vrais : ton code n'a rien à changer.
- **Une offre de test** se crée côté backend avec `python -m app.create_test_offer` (« Billet de test », 200 XOF (le minimum accepté par SasPay), 50 places, en vente dès aujourd'hui).
- **Adresse email de test** : utilise une vraie adresse. Les domaines réservés comme `@test.local` sont refusés (`422`).
- **Avec une clé sandbox** (`sk_test_...`) côté backend, tout le parcours est réel mais sans argent. Le dernier chiffre du numéro de téléphone saisi décide du résultat : `0` = succès, `1` = échec, `2` = solde insuffisant, `9` = reste en attente. Cette règle n'existe qu'en sandbox : en production, les clients utilisent leur vrai numéro.
- **En local, le webhook ne t'atteint pas** : SasPay ne peut pas joindre `localhost`. Ce n'est pas grave, car `GET /payments/{reference}` va lui-même chercher le résultat chez SasPay. Le parcours marche donc quand même.
- **CORS :** l'adresse de ton front doit figurer dans `ALLOWED_ORIGINS` côté backend. `http://localhost:3000` et `http://localhost:5173` y sont déjà.

---

## 11. Checklist avant la mise en ligne

- [ ] `VITE_API_URL` vaut `https://api.pycon.ci`
- [ ] `success_url` pointe vers le vrai domaine (pas `localhost`)
- [ ] Aucun prix, aucuns frais et aucun domaine SasPay écrits en dur
- [ ] Le bouton « Payer » se désactive au premier clic
- [ ] La billetterie propose de reprendre un paiement laissé en cours
- [ ] La page de retour fonctionne aussi sans `?reference=` (avec le `localStorage`)
- [ ] Le site n'affiche jamais « Paiement réussi » sans `status === "completed"`
- [ ] Les messages d'erreur de la section 8 sont tous prévus
- [ ] Un achat complet en sandbox a été testé : succès, échec, abandon, lien expiré
