import { useId } from 'react';
import type { Locale } from './config';

// Small drawn flags for the language menu (user choice, 8 Dec 2026: Tunisia for Arabic, France
// for French, the United Kingdom for English). Drawn here, not flag emoji, because Windows shows
// flag emoji as two letters. They are decoration: the language name is always written next to
// them.

function Tunisia() {
  return (
    <>
      <rect width="30" height="20" fill="#E70013" />
      <circle cx="15" cy="10" r="5" fill="#fff" />
      <circle cx="14.4" cy="10" r="3.75" fill="#E70013" />
      <circle cx="15.3" cy="10" r="3" fill="#fff" />
      <polygon
        fill="#E70013"
        points="14.20,10.00 15.51,9.57 15.51,8.19 16.32,9.31 17.64,8.88 16.83,10.00 17.64,11.12 16.32,10.69 15.51,11.81 15.51,10.43"
      />
    </>
  );
}

function France() {
  return (
    <>
      <rect width="30" height="20" fill="#fff" />
      <rect width="10" height="20" fill="#002395" />
      <rect x="20" width="10" height="20" fill="#ED2939" />
    </>
  );
}

function UnitedKingdom({ id }: { id: string }) {
  // The usual 60×30 drawing, scaled into the same 30×20 box (cropped at the sides).
  return (
    <g transform="translate(-5 0) scale(0.6667)">
      <clipPath id={`${id}-t`}>
        <path d="M30,15 h30 v15 z v15 h-30 z h-30 v-15 z v-15 h30 z" />
      </clipPath>
      <path d="M0,0 v30 h60 v-30 z" fill="#012169" />
      <path d="M0,0 L60,30 M60,0 L0,30" stroke="#fff" strokeWidth="6" />
      <path
        d="M0,0 L60,30 M60,0 L0,30"
        clipPath={`url(#${id}-t)`}
        stroke="#C8102E"
        strokeWidth="4"
      />
      <path d="M30,0 v30 M0,15 h60" stroke="#fff" strokeWidth="10" />
      <path d="M30,0 v30 M0,15 h60" stroke="#C8102E" strokeWidth="6" />
    </g>
  );
}

export function Flag({ locale }: { locale: Locale }) {
  const id = useId().replace(/:/g, '');
  return (
    <svg className="flag" viewBox="0 0 30 20" width="21" height="14" aria-hidden="true">
      {locale === 'ar' ? <Tunisia /> : locale === 'fr' ? <France /> : <UnitedKingdom id={id} />}
    </svg>
  );
}
