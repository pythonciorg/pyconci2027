# Paiement des billets : guide pour le front-end

Ce guide explique comment brancher l'achat de billets sur l'API du backend. Tu n'as besoin d'aucune connaissance de GeniusPay : le backend s'occupe de tout ce qui le concerne.

- **URL de l'API en local :** `http://localhost:8000` (pas de préfixe `/api`)
- **Documentation interactive :** `http://localhost:8000/docs` (Swagger), pour essayer chaque route
- **Format :** JSON partout, en-tête `Content-Type: application/json`
- **Référence de chaque route** (champs, réponses, erreurs) : [BILLETTERIE_API.md](BILLETTERIE_API.md)

---

## 1. Les 3 règles à retenir

1. **Le front ne parle jamais à GeniusPay.** Il parle au backend, qui lui donne un lien. Le front redirige le client vers ce lien, et c'est tout.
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
| **`checkout_url`** | L'adresse de la page de paiement GeniusPay. Elle est valable **15 minutes**. |

---

## 3. Les pages à prévoir côté front

| Page | Rôle |
|---|---|
| **Billetterie** | Affiche les catégories, avec le formulaire (quantité, nom, email, téléphone) et le bouton « Payer ». |
| **Retour de paiement** | La page où GeniusPay renvoie le client. Elle demande le résultat au backend et l'affiche. |

Une seule page de retour suffit pour le succès comme pour l'échec : c'est le backend qui donne le vrai résultat. Tu peux quand même faire deux adresses, `/paiement/succes` et `/paiement/echec`, pour afficher un premier message différent en attendant la réponse.

---

## 4. Le parcours, étape par étape

```
 Client            Front                        Backend                    GeniusPay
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
    cancel_url: `${window.location.origin}/paiement/echec`,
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
  "checkout_url": "https://pay.geniuspay.ci/..."
}
```

- `success_url` : où revient le client si le paiement a réussi.
- `cancel_url` : où il revient s'il abandonne ou si le paiement échoue.
- **N'ajoute pas toi-même `?reference=` :** le backend l'ajoute aux deux adresses. Tes propres paramètres (par exemple `?lang=en`) sont conservés.
- `checkout_url` n'est renvoyé qu'ici : il ne réapparaît pas dans `GET /payments/{reference}`.

### ④ Rediriger vers GeniusPay

```js
// Garde la référence au cas où le client reviendrait sans elle (voir section 7).
localStorage.setItem("pyconci_last_payment", payment.reference);
window.location.href = payment.checkout_url;
```

Le client choisit Mobile Money ou carte sur la page GeniusPay et paie.

### ⑤ Le retour sur ton site

GeniusPay renvoie le client sur, par exemple :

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
| `pending` | Non | « Nous attendons la confirmation de votre paiement… » avec un indicateur de chargement | Continuer d'interroger |
| `processing` | Non | Même message | Continuer d'interroger |
| `completed` | **Oui** | « Paiement confirmé ! Vos billets ont été envoyés à *email*. Pensez à vérifier vos spams. » | Arrêter, vider le `localStorage` |
| `failed` | **Oui** | « Le paiement n'a pas abouti. » | Bouton « Réessayer » (section 6) |
| `cancelled` | **Oui** | « Paiement annulé ou lien expiré. » | Bouton « Réessayer » (section 6) |
| `refunded` | **Oui** | « Ce paiement a été remboursé. » | Arrêter |

Si le statut est toujours en attente au bout de 2 minutes, affiche : « La confirmation prend plus de temps que prévu. Vous recevrez vos billets par email dès qu'elle arrive. » Tu peux ajouter un bouton « Vérifier à nouveau ». Le backend continue de suivre le paiement de son côté.

`order_status` donne l'état de la **commande** : `en_attente`, `payé`, `échoué` ou `annulé`. Il sert surtout à choisir le bouton à proposer (section 6).

---

## 6. Réessayer un paiement

| Situation | Que faire |
|---|---|
| `order_status` vaut `en_attente` | Rappeler `POST /payments` avec le **même `order_id`**. Tu obtiens une nouvelle `reference` et un nouveau `checkout_url`. |
| `order_status` vaut `échoué` ou `annulé` | La commande est close et ses places sont libérées : refaire une commande (`POST /orders`), puis un paiement. |

Le client ne peut pas payer deux fois la même commande : même si deux tentatives aboutissent, il ne reçoit qu'une seule série de billets.

---

## 7. Cas particuliers à gérer

| Cas | Solution |
|---|---|
| **Double clic sur « Payer »** | Désactive le bouton dès le premier clic : chaque appel à `POST /payments` crée une nouvelle tentative. |
| **Le client revient sans `?reference=`** (bouton retour, onglet fermé) | Utilise la référence gardée dans `localStorage` à l'étape ④. |
| **Le client rouvre la page de retour plus tard** | Aucun problème : `GET /payments/{reference}` renvoie toujours le dernier statut. |
| **Lien de paiement expiré** (plus de 15 minutes) | Le statut passera à `cancelled` : propose « Réessayer ». |
| **Le client ferme GeniusPay sans payer** | Il revient sur `cancel_url`, le statut reste `pending` puis passe à `cancelled` : propose « Réessayer ». |
| **Erreur `502` sur `POST /payments`** | GeniusPay est momentanément indisponible : « Le paiement est indisponible, réessayez dans un instant. » La commande reste valable. |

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
| `POST /payments` | `422` | (liste des champs) | Il manque `success_url` ou `cancel_url` (bug front) |
| `POST /payments` | `429` | — | Plus de 10 essais par minute : « Patientez un instant. » |
| `POST /payments` | `502` | `Le service de paiement est indisponible, réessayez` | Bouton « Réessayer » |
| `GET /payments/{ref}` | `404` | `Paiement introuvable` | Référence fausse ou incomplète : « Paiement introuvable. » |
| `GET /payments/{ref}` | `429` | — | Plus de 30 appels par minute : espacer les appels |

---

## 9. Exemple complet de page de retour (React)

```jsx
import { useEffect, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL; // ex. http://localhost:8000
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
          if (data.status === "completed") localStorage.removeItem("pyconci_last_payment");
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
    const res = await fetch(`${API_URL}/payments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        order_id: payment.order_id,
        success_url: `${window.location.origin}/paiement/succes`,
        cancel_url: `${window.location.origin}/paiement/echec`,
      }),
    });
    if (!res.ok) return setError("Impossible de relancer le paiement. Réessayez dans un instant.");
    const next = await res.json();
    localStorage.setItem("pyconci_last_payment", next.reference);
    window.location.href = next.checkout_url;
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

- **Sans clé GeniusPay**, le backend peut tourner en **mode simulation** (`GENIUSPAY_SIMULATION=true`, voir le README). `checkout_url` mène alors à une fausse page de paiement avec trois boutons : réussi, échoué, abandonné. Le retour sur ton site, le statut, les billets et l'email sont les vrais : ton code n'a rien à changer.
- **Une offre de test** se crée côté backend avec `python -m app.create_test_offer` (« Billet de test », 1 000 XOF, 50 places, en vente dès aujourd'hui).
- **Adresse email de test** : utilise une vraie adresse. Les domaines réservés comme `@test.local` sont refusés (`422`).
- **Avec une clé sandbox** (`sk_sandbox_...`) côté backend, tout le parcours est réel mais sans argent : la page GeniusPay sandbox laisse choisir l'issue (succès, échec…).
- **En local, le webhook ne t'atteint pas** : GeniusPay ne peut pas joindre `localhost`. Ce n'est pas grave, car `GET /payments/{reference}` va lui-même chercher le résultat chez GeniusPay. Le parcours marche donc quand même.
- **CORS :** l'adresse de ton front doit figurer dans `ALLOWED_ORIGINS` côté backend. `http://localhost:3000` et `http://localhost:5173` y sont déjà.

---

## 11. Checklist avant la mise en ligne

- [ ] `success_url` et `cancel_url` pointent vers le vrai domaine (pas `localhost`)
- [ ] Le bouton « Payer » se désactive au premier clic
- [ ] La page de retour fonctionne aussi sans `?reference=` (avec le `localStorage`)
- [ ] Le site n'affiche jamais « Paiement réussi » sans `status === "completed"`
- [ ] Les messages d'erreur de la section 8 sont tous prévus
- [ ] Un achat complet en sandbox a été testé : succès, échec, abandon, lien expiré
