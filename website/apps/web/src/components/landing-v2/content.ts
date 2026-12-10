// Landing copy in one place; its French and Arabic are in src/i18n/tables/landing.ts. Every product claim here is backed by
// the implemented prototype (see README "Capability claims").

import { msg } from '@/i18n/config';

export const NAV_LINKS = [
  { id: 'story', label: msg('How it works') },
  { id: 'capabilities', label: msg('Platform') },
  { id: 'crafts', label: msg('Crafts') },
  { id: 'playground', label: msg('Try it') },
  { id: 'nasouj', label: msg('Nasouj') },
  { id: 'partners', label: msg('Partners') },
] as const;

export const HERO = {
  eyebrow: msg('Corporate gifting, made by hand in Tunisia'),
  // Existing approved headline, kept verbatim.
  title: [msg('Meaningful gifts.'), msg('Greater impact.')],
  lead: msg(
    'NASJ connects companies with rural women artisans and the associations and cooperatives that support them, turning employee gifts, event gifts and CSR budgets into work and visibility for handmade craft.',
  ),
  primary: { label: msg('Browse the catalog'), href: '/catalog' },
  secondary: { label: msg('See how it works'), href: '#story' },
} as const;

export interface StoryChapter {
  id: string;
  number: string;
  kicker: string;
  title: string;
  text: string;
}

export const STORY_INTRO = {
  title: msg('Many hands. One creation.'),
  text: msg(
    'Follow one gift set from a company’s brief to a finished, traceable piece made by hand.',
  ),
};

export const STORY: readonly StoryChapter[] = [
  {
    id: 'imagine',
    number: '01',
    kicker: msg('Imagine'),
    title: msg('Every gift begins with a brief.'),
    text: msg(
      'A company describes the product, the quantity, the destination and the date. NASJ turns it into a structured request for quotation.',
    ),
  },
  {
    id: 'match',
    number: '02',
    kicker: msg('Match'),
    title: msg('Find the hands that can make it.'),
    text: msg(
      'Artisanes declare how many pieces they can make, for which craft and in which period. NASJ plans against that declared capacity instead of guessing.',
    ),
  },
  {
    id: 'choose',
    number: '03',
    kicker: msg('Choose'),
    title: msg('One design, chosen with care.'),
    text: msg(
      'Start from catalog examples and specifications and settle the piece. Associations then bring the offer to their artisanes, and each one accepts or declines for herself.',
    ),
  },
  {
    id: 'create',
    number: '04',
    kicker: msg('Create'),
    title: msg('Craft, with clarity at every step.'),
    text: msg(
      'Material handovers, cumulative production and quality checks are recorded, so everyone sees where the order stands.',
    ),
  },
  {
    id: 'deliver',
    number: '05',
    kicker: msg('Deliver'),
    title: msg('From a brief to something real.'),
    text: msg(
      'The company confirms what arrived. A QR page tells the story behind each piece and the hands that made it.',
    ),
  },
];

export const CRAFTS = [
  {
    name: msg('Embroidery'),
    status: msg('Starting craft'),
    text: msg('The first production journey NASJ is built around.'),
    image: '/landing/embroidery.jpg',
    alt: msg('A hand stitching gold thread onto fabric'),
  },
  {
    name: msg('Textile weaving'),
    status: msg('Joining'),
    text: msg('Patterned textiles, the craft our name comes from.'),
    image: '/marketplace/kilim.jpg',
    alt: msg('A flat-woven kilim with geometric patterns'),
  },
  {
    name: msg('Basket making'),
    status: msg('Joining'),
    text: msg('Natural fibres, shaped by hand.'),
    image: '/marketplace/colour-baskets.jpg',
    alt: msg('Colourful woven baskets'),
  },
  {
    name: msg('Pottery'),
    status: msg('Joining'),
    text: msg('Handmade ceramics.'),
    image: '/marketplace/clay-vase.jpg',
    alt: msg('A handmade clay vase'),
  },
  {
    name: msg('Other crafts'),
    status: msg('Planned'),
    text: msg('More crafts will join as the network grows.'),
    image: '/landing/workshop.jpg',
    alt: msg('A workshop with embroidered fabric on a wooden table'),
  },
] as const;

export const FAQ = [
  {
    q: msg('Is NASJ live?'),
    a: msg(
      'NASJ is a working prototype. It is shown with fictional organizations and sample data.',
    ),
  },
  {
    q: msg('Do artisanes have to accept every order?'),
    a: msg(
      'No. Every offer is voluntary. Each artisane sees the work, the pay and the terms, and accepts or declines for herself.',
    ),
  },
  {
    q: msg('How is capacity decided?'),
    a: msg(
      'Artisanes declare it themselves: how many pieces, for which craft and in which period. It is never inferred from wearable or health data.',
    ),
  },
  {
    q: msg('How do companies see prices?'),
    a: msg('You receive a quotation in Tunisian dinars and review it in full before you commit.'),
  },
  {
    q: msg('Are payments real?'),
    a: msg(
      'Not yet. Settlement in the prototype is simulated and clearly labelled. Real contracts and banking are outside the current prototype.',
    ),
  },
  {
    q: msg('Which crafts are available?'),
    a: msg(
      'Embroidery is the starting craft. Textile weaving, basket making and pottery are joining, and more crafts will follow as the network grows.',
    ),
  },
] as const;

export const TRUST = [
  {
    title: msg('Consent first'),
    text: msg(
      'Associations act for an artisane only within the consent and permissions she has given.',
    ),
  },
  {
    title: msg('Her choice'),
    text: msg(
      'Offers are voluntary. Declining is always an option, and a declined offer releases its reservation.',
    ),
  },
  {
    title: msg('A record that stays'),
    text: msg(
      'Production, quality and handovers are recorded, and access is kept in an append-only audit.',
    ),
  },
  {
    title: msg('Honest money'),
    text: msg(
      'Simulated settlement is labelled as simulated. Nothing pretends to be a verified payment.',
    ),
  },
] as const;
