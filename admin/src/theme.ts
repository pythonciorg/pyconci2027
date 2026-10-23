import type { ThemeConfig } from 'antd'

// Couleurs de la charte PyCon CI 2027.
export const BRAND = {
  green: '#11312c', // barre latérale, boutons, textes forts
  amber: '#ffbc55', // accent : barre du haut, élément actif, mises en avant
  white: '#ffffff',
  page: '#f3f5f4', // fond des pages, légèrement teinté de vert
  greenSoft: 'rgba(255, 255, 255, 0.72)', // texte secondaire sur fond vert
}

// Couleurs des graphiques à plusieurs séries, vérifiées pour le daltonisme
// (le vert et l'ambre de la charte sont trop sombre / trop clair pour des séries).
export const CHART = {
  blue: '#5a6fd0',
  amber: '#c98a1c',
  green: '#0f8a68',
  red: '#c8503f',
  single: '#11312c', // une seule série : la couleur de la charte
}

export const antdTheme: ThemeConfig = {
  token: {
    colorPrimary: BRAND.green,
    colorLink: BRAND.green,
    colorTextHeading: BRAND.green,
    colorBgLayout: BRAND.page,
    borderRadius: 10,
    fontFamily: "'Poppins', -apple-system, 'Segoe UI', Roboto, sans-serif",
  },
  components: {
    Layout: { siderBg: BRAND.green, headerBg: 'transparent' },
    Menu: {
      darkItemBg: BRAND.green,
      darkSubMenuItemBg: BRAND.green,
      darkItemColor: BRAND.greenSoft,
      darkItemHoverColor: BRAND.white,
      darkItemHoverBg: 'rgba(255, 255, 255, 0.08)',
      darkItemSelectedBg: BRAND.amber,
      darkItemSelectedColor: BRAND.green,
      itemBorderRadius: 999,
      itemHeight: 44,
      itemMarginInline: 12,
    },
    Card: { borderRadiusLG: 14, headerFontSize: 18 },
    Segmented: { itemSelectedBg: BRAND.amber, itemSelectedColor: BRAND.green },
  },
}
