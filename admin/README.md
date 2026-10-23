# Interface d'administration PyCon CI

Back-office de PyCon Côte d'Ivoire 2027, pour l'équipe d'organisation (rôles `admin`, `moderator`, `staff`).
Application React séparée du site public, qui consomme l'API FastAPI de ce dépôt.

**Stack** : React 19 · TypeScript · Vite · [Ant Design 6](https://ant.design/) · TanStack Query · React Router.

## Lancer en local

Prérequis : Node.js 20 ou plus, et l'API démarrée sur http://127.0.0.1:8000.

```bash
cd admin
npm install        # la première fois seulement
npm run dev
```

L'interface est sur **http://localhost:5173**. Ce port est déjà autorisé dans `ALLOWED_ORIGINS` du `.env` de l'API.

Pour viser une autre adresse d'API, copier `.env.example` en `.env.local` et modifier `VITE_API_URL`.

| Commande | Rôle |
|---|---|
| `npm run dev` | Serveur de développement, rechargé à chaque modification |
| `npm run build` | Vérifie les types puis produit la version de production dans `dist/` |
| `npm run lint` | Analyse du code (oxlint) |
| `npm run preview` | Sert la version de `dist/` pour la tester |

## Se connecter

La connexion suit le même parcours que l'API : email + mot de passe, puis **code à 6 chiffres reçu par email** (avec « Renvoyer le code » après 60 secondes).

Seuls les comptes `admin`, `moderator` et `staff` peuvent entrer ; un compte `participant` est refusé. Le premier admin se crée en ligne de commande (à la racine du projet) :

```bash
python -m app.create_admin adresse@exemple.com
# dans Docker : docker exec -it pyconci_api python -m app.create_admin adresse@exemple.com
```

Ensuite, un admin donne les rôles moderator / staff depuis l'écran **Utilisateurs**.

## Ce que voit chaque rôle

| Écran | admin | moderator | staff |
|---|:-:|:-:|:-:|
| Tableau de bord (`/dashboard`) | ✅ | | |
| Propositions CFP (`/cfp`) : statut et note interne | ✅ | ✅ | ✅ |
| Catégories de billets (`/categories`) : prix, places, période de vente | ✅ | | |
| Commandes (`/orders`) : renvoi et téléchargement des billets | ✅ | | |
| Contrôle des billets (`/scan`) | ✅ | | ✅ |
| Billets (`/tickets`) | ✅ (modification) | | ✅ (lecture) |
| Signalements (`/reports`) : statut, note de suivi | ✅ | | |
| Utilisateurs (`/users`) : rôle, activation | ✅ | | |

Après connexion, chacun arrive sur le premier écran auquel il a accès. Masquer un menu n'est que du confort : c'est l'API (`require_role`) qui protège réellement chaque route.

## Contrôle des billets à l'entrée

L'écran `/scan` est fait pour un téléphone : il ouvre la caméra arrière et lit le QR code du billet. Le verdict s'affiche en grand, avec le nom du titulaire pour vérifier son identité :

- **vert** : entrée autorisée, le billet passe à « utilisé » ;
- **orange** : billet déjà utilisé (deuxième passage, ou billet copié) ;
- **rouge** : billet annulé ou inconnu.

Un champ permet de saisir le code à la main si la caméra ne lit pas le QR code. Les 20 derniers scans restent affichés.

**La caméra exige HTTPS.** Elle fonctionne sur `http://localhost`, mais pas sur `http://192.168.x.x:5173` depuis un téléphone. Le jour J, l'interface doit donc être servie en HTTPS. Pour un remboursement ou une erreur de scan, un admin remet le billet à « valide » depuis l'écran **Billets**.

## Charte graphique

Les couleurs sont définies une seule fois dans `src/theme.ts` :

| Couleur | Rôle |
|---|---|
| `#11312c` (vert foncé) | Barre latérale, boutons, titres, carte mise en avant |
| `#ffbc55` (ambre) | Barre du haut, entrée de menu active, bouton de déconnexion |
| `#ffffff` (blanc) | Cartes, tuile du logo |

Le logo est `public/logo.png`. L'icône d'onglet `public/favicon.png` est le serpent orange du logo, aussi utilisé quand le menu est replié. Les graphiques à plusieurs séries (l'anneau CFP) utilisent les couleurs `CHART` de `theme.ts`, vérifiées pour le daltonisme : le vert de la charte est trop sombre, et l'ambre trop clair, pour servir de couleurs de séries.

## Organisation du code

```
admin/
├── .env.example            # VITE_API_URL
├── index.html
└── src/
    ├── main.tsx            # Point d'entrée : thème Ant Design (fr), React Query, routeur, AuthProvider
    ├── App.tsx             # Les routes, et quel rôle accède à quelle page
    ├── config.ts           # Adresse de l'API, rôles autorisés
    ├── theme.ts            # Charte : couleurs, police Poppins, thème Ant Design, couleurs des graphiques
    ├── format.ts           # Montants en FCFA, dates
    ├── api/
    │   ├── client.ts       # api() : appels HTTP, token, rafraîchissement automatique, erreurs
    │   └── types.ts        # Types des réponses (copiés des schémas Pydantic)
    ├── auth/
    │   ├── tokenStore.ts   # Stockage des tokens (localStorage) et de l'otp_token (sessionStorage)
    │   ├── AuthContext.ts  # useAuth()
    │   ├── AuthProvider.tsx# Connexion, code, renvoi, déconnexion, contrôle du rôle
    │   └── guards.tsx      # RequireAuth (connecté ?) et RequireRole (bon rôle ?)
    ├── layout/
    │   ├── navigation.tsx  # Entrées du menu et rôles associés
    │   └── AdminLayout.tsx # Menu latéral, en-tête, bouton de déconnexion
    └── pages/
        ├── LoginPage.tsx   # Email + mot de passe, puis code
        ├── DashboardPage.tsx # Chiffres clés, ventes par jour, remplissage, CFP
        ├── cfp/
        │   ├── CfpPage.tsx # Liste, filtres, fiche détaillée, note interne, changement de statut
        │   └── status.ts   # Libellés et couleurs des statuts
        ├── sales/
        │   ├── CategoriesPage.tsx # Catégories : prix, places, période de vente
        │   ├── OrdersPage.tsx  # Commandes : recherche, filtres, fiche client et paiement, renvoi des billets
        │   ├── ScanPage.tsx    # Contrôle à l'entrée : caméra ou saisie du code
        │   ├── TicketsPage.tsx # Billets : recherche, changement de statut avec note
        │   └── status.ts       # Libellés et couleurs des statuts de commande et de billet
        ├── reports/
        │   ├── ReportsPage.tsx # Signalements : description, contact, note de suivi, statut
        │   └── status.ts       # Libellés des statuts, clé partagée avec le compteur du menu
        └── users/
            └── UsersPage.tsx   # Comptes : recherche, rôle, activation
```

## Comment ça marche

- **Appels à l'API** : toujours via `api()` de `src/api/client.ts`. Il ajoute `Authorization: Bearer …`, transforme les erreurs FastAPI en messages lisibles, et si l'API répond `401`, il appelle `/auth/refresh` une fois puis rejoue la requête. Si le rafraîchissement échoue, l'utilisateur est renvoyé vers la connexion.
- **Données** : chaque écran utilise `useQuery` (lecture) et `useMutation` (modification) de TanStack Query. Après une modification, `invalidateQueries` recharge la liste concernée.
- **Tokens** : `access_token` et `refresh_token` sont dans le `localStorage` (la session survit à la fermeture du navigateur) ; l'`otp_token` est dans le `sessionStorage`, ce qui permet de recharger la page pendant la saisie du code.

## Ajouter un écran

1. Créer la page dans `src/pages/` (s'inspirer de `cfp/CfpPage.tsx` : `useQuery` + `Table` d'Ant Design).
2. Ajouter ses types dans `src/api/types.ts`.
3. Ajouter une entrée dans `NAV_ITEMS` (`src/layout/navigation.tsx`) avec les rôles autorisés.
4. Ajouter la `<Route>` dans `src/App.tsx`, entourée de `<RequireRole roles={[...]}>`.
