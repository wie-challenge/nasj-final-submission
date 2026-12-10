// Fictional, deterministic sample data for the landing-page playground.
// Nothing here is read from or written to the NASJ API. Amounts are illustrative only.

import { msg } from '@/i18n/config';

export type DemoCraftId = 'embroidery' | 'weaving' | 'baskets' | 'pottery';

export interface DemoCraft {
  id: DemoCraftId;
  name: string;
  product: string;
  /** Illustrative artisan pay per piece, in millimes (1 TND = 1000 millimes). */
  labourPerPiece: number;
  /** Illustrative materials per piece, in millimes. */
  materialsPerPiece: number;
  image: string;
}

export interface DemoArtisane {
  id: string;
  name: string;
  association: string;
  village: string;
  /** Pieces she declared she can make in the delivery window. */
  declaredPieces: number;
}

export const DEMO_CRAFTS: readonly DemoCraft[] = [
  {
    id: 'embroidery',
    name: msg('Embroidery'),
    product: msg('Embroidered pouch'),
    labourPerPiece: 28_000,
    materialsPerPiece: 9_500,
    image: '/landing/embroidery.jpg',
  },
  {
    id: 'weaving',
    name: msg('Textile weaving'),
    product: msg('Woven table runner'),
    labourPerPiece: 42_000,
    materialsPerPiece: 14_000,
    image: '/marketplace/kilim-runner.jpg',
  },
  {
    id: 'baskets',
    name: msg('Basket making'),
    product: msg('Palm-fibre basket'),
    labourPerPiece: 24_000,
    materialsPerPiece: 6_000,
    image: '/marketplace/colour-baskets.jpg',
  },
  {
    id: 'pottery',
    name: msg('Pottery'),
    product: msg('Glazed bowl'),
    labourPerPiece: 22_000,
    materialsPerPiece: 7_500,
    image: '/marketplace/blue-bowl.jpg',
  },
];

/** Fictional artisanes. Names and villages are invented for the demonstration. */
export const DEMO_ARTISANES: readonly DemoArtisane[] = [
  {
    id: 'a1',
    name: msg('Artisane A'),
    association: msg('Association Al Amal (fictional)'),
    village: 'Village 1',
    declaredPieces: 30,
  },
  {
    id: 'a2',
    name: msg('Artisane B'),
    association: msg('Association Al Amal (fictional)'),
    village: 'Village 1',
    declaredPieces: 20,
  },
  {
    id: 'a3',
    name: msg('Artisane C'),
    association: msg('Coopérative Nour (fictional)'),
    village: 'Village 2',
    declaredPieces: 25,
  },
  {
    id: 'a4',
    name: msg('Artisane D'),
    association: msg('Coopérative Nour (fictional)'),
    village: 'Village 2',
    declaredPieces: 15,
  },
];

/** Illustrative NASJ coordination share applied to labour + materials, in basis points. */
export const DEMO_COORDINATION_BPS = 1500;

export const DEMO_QUANTITY = { min: 10, max: 120, step: 10, initial: 50 } as const;

export const DEMO_MILESTONES = [
  msg('Materials handed over'),
  msg('In production'),
  msg('Quality checked'),
  msg('Shipped'),
  msg('Receipt confirmed'),
] as const;
