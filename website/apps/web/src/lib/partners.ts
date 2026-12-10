export type PartnerLocale = 'en' | 'fr' | 'ar';

export interface PartnerLogoAsset {
  src: string;
  width: number;
  height: number;
}

export interface PartnerEntry {
  id: string;
  name: string;
  logo: PartnerLogoAsset;
  alt: Record<PartnerLocale, string>;
  url: string;
  order: number;
  description?: Partial<Record<PartnerLocale, string>>;
}

export interface PartnersSectionCopy {
  dir: 'ltr' | 'rtl';
  title: string;
  subtitle: string;
  visitLabel: string;
  localeSwitcherLabel: string;
}

export const PARTNER_LOCALES: readonly { id: PartnerLocale; label: string }[] = [
  { id: 'en', label: 'English' },
  { id: 'fr', label: 'Français' },
  { id: 'ar', label: 'العربية' },
];

export const PARTNERS_COPY: Record<PartnerLocale, PartnersSectionCopy> = {
  en: {
    dir: 'ltr',
    title: 'Our Partners',
    subtitle: 'Building a stronger ecosystem through meaningful collaborations.',
    visitLabel: 'Visit official website',
    localeSwitcherLabel: 'Partners section language',
  },
  fr: {
    dir: 'ltr',
    title: 'Nos partenaires',
    subtitle: 'Construire un écosystème plus fort grâce à des collaborations durables.',
    visitLabel: 'Visiter le site officiel',
    localeSwitcherLabel: 'Langue de la section partenaires',
  },
  ar: {
    dir: 'rtl',
    title: 'شركاؤنا',
    subtitle: 'نبني منظومة أقوى من خلال شراكات مثمرة.',
    visitLabel: 'زيارة الموقع الرسمي',
    localeSwitcherLabel: 'لغة قسم الشركاء',
  },
};

/**
 * Configuration-driven partner registry.
 * To add a partner, place its official logo asset in `public/partners/`
 * and append a new entry below with the next `order` value.
 */
export const PARTNERS: readonly PartnerEntry[] = [
  {
    id: 'avyloai',
    name: 'AvyloAI',
    logo: {
      src: '/partners/avyloai-logo.svg',
      width: 1576,
      height: 447,
    },
    alt: {
      en: 'AvyloAI official logo',
      fr: 'Logo officiel AvyloAI',
      ar: 'الشعار الرسمي لشركة AvyloAI',
    },
    url: 'https://avyloai.com',
    order: 1,
  },
];

/** Returns partners sorted by their configured display order. */
export function getOrderedPartners(partners: readonly PartnerEntry[] = PARTNERS): PartnerEntry[] {
  return [...partners].sort((a, b) => a.order - b.order);
}

/** Returns localized copy and text direction for the partners section. */
export function getPartnersCopy(locale: PartnerLocale): PartnersSectionCopy {
  return PARTNERS_COPY[locale] ?? PARTNERS_COPY.en;
}
