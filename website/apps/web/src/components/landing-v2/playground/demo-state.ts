// Pure state for the landing-page playground. Local to the browser tab: no network, no API,
// no persistence. Kept framework-free so it can be unit tested with `tsx --test`.
import {
  DEMO_ARTISANES,
  DEMO_COORDINATION_BPS,
  DEMO_CRAFTS,
  DEMO_MILESTONES,
  DEMO_QUANTITY,
  type DemoArtisane,
  type DemoCraft,
  type DemoCraftId,
} from './demo-data';

export const DEMO_STEPS = [
  'brief',
  'capacity',
  'offers',
  'quote',
  'production',
  'delivered',
] as const;
export type DemoStep = (typeof DEMO_STEPS)[number];
export type OfferDecision = 'pending' | 'accepted' | 'declined';

export interface DemoState {
  step: number;
  craftId: DemoCraftId;
  projectName: string;
  quantity: number;
  deliveryWeeks: number;
  decisions: Record<string, OfferDecision>;
  /** Index of the last completed milestone, -1 before production starts. */
  milestone: number;
}

export type DemoAction =
  | { type: 'setCraft'; craftId: DemoCraftId }
  | { type: 'setName'; name: string }
  | { type: 'setQuantity'; quantity: number }
  | { type: 'setWeeks'; weeks: number }
  | { type: 'decide'; artisaneId: string; decision: OfferDecision }
  | { type: 'goTo'; step: number }
  | { type: 'next' }
  | { type: 'back' }
  | { type: 'advanceMilestone' }
  | { type: 'reset' };

export const NAME_MAX = 60;
export const WEEKS = { min: 3, max: 12, initial: 6 } as const;

function pendingDecisions(): Record<string, OfferDecision> {
  return Object.fromEntries(DEMO_ARTISANES.map((artisane) => [artisane.id, 'pending']));
}

export function initialDemoState(): DemoState {
  return {
    step: 0,
    craftId: 'embroidery',
    projectName: 'Year-end team gifts',
    quantity: DEMO_QUANTITY.initial,
    deliveryWeeks: WEEKS.initial,
    decisions: pendingDecisions(),
    milestone: -1,
  };
}

export function clampQuantity(value: number): number {
  if (!Number.isFinite(value)) return DEMO_QUANTITY.initial;
  const stepped = Math.round(value / DEMO_QUANTITY.step) * DEMO_QUANTITY.step;
  return Math.min(DEMO_QUANTITY.max, Math.max(DEMO_QUANTITY.min, stepped));
}

export function clampWeeks(value: number): number {
  if (!Number.isFinite(value)) return WEEKS.initial;
  return Math.min(WEEKS.max, Math.max(WEEKS.min, Math.round(value)));
}

export function getCraft(id: DemoCraftId): DemoCraft {
  return DEMO_CRAFTS.find((craft) => craft.id === id) ?? DEMO_CRAFTS[0];
}

/** Declarations cover a 6-week window; a longer or shorter window scales them down to whole pieces. */
export const DECLARATION_WEEKS = 6;
export function capacityFor(artisane: DemoArtisane, weeks: number): number {
  return Math.floor((artisane.declaredPieces * clampWeeks(weeks)) / DECLARATION_WEEKS);
}

export interface Allocation {
  artisane: DemoArtisane;
  capacity: number;
  pieces: number;
}

/**
 * Splits the quantity across artisanes in a fixed order, never above what each declared.
 * With `onlyAccepted`, only artisanes who accepted the offer receive pieces.
 */
export function allocate(state: DemoState, onlyAccepted: boolean): Allocation[] {
  let remaining = state.quantity;
  const result: Allocation[] = [];
  for (const artisane of DEMO_ARTISANES) {
    const decision = state.decisions[artisane.id];
    const eligible = onlyAccepted ? decision === 'accepted' : decision !== 'declined';
    const capacity = capacityFor(artisane, state.deliveryWeeks);
    const pieces = eligible ? Math.min(capacity, remaining) : 0;
    remaining -= pieces;
    result.push({ artisane, capacity, pieces });
  }
  return result;
}

export function coveredPieces(state: DemoState, onlyAccepted: boolean): number {
  return allocate(state, onlyAccepted).reduce((sum, item) => sum + item.pieces, 0);
}

export function declaredTotal(weeks: number): number {
  return DEMO_ARTISANES.reduce((sum, artisane) => sum + capacityFor(artisane, weeks), 0);
}

export interface Quotation {
  labour: number;
  materials: number;
  coordination: number;
  total: number;
  perPiece: number;
}

/** Illustrative quotation in millimes. Integer arithmetic only, so totals always add up. */
export function quote(state: DemoState): Quotation {
  const craft = getCraft(state.craftId);
  const labour = craft.labourPerPiece * state.quantity;
  const materials = craft.materialsPerPiece * state.quantity;
  const coordination = Math.round(((labour + materials) * DEMO_COORDINATION_BPS) / 10_000);
  const total = labour + materials + coordination;
  return { labour, materials, coordination, total, perPiece: Math.round(total / state.quantity) };
}

/** Formats millimes as Tunisian dinars, e.g. 1234500 → "1 234,500 TND". */
export function formatTnd(millimes: number): string {
  const sign = millimes < 0 ? '-' : '';
  const abs = Math.abs(Math.round(millimes));
  const dinars = Math.floor(abs / 1000)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  const rest = (abs % 1000).toString().padStart(3, '0');
  return `${sign}${dinars},${rest} TND`;
}

/** Whether the visitor may leave step `index` going forward. */
export function stepComplete(state: DemoState, index: number): boolean {
  switch (DEMO_STEPS[index]) {
    case 'brief': {
      const name = state.projectName.trim();
      return name.length > 0 && name.length <= NAME_MAX;
    }
    case 'capacity':
      return coveredPieces(state, false) >= state.quantity;
    case 'offers':
      return coveredPieces(state, true) >= state.quantity;
    case 'quote':
      return true;
    case 'production':
      return state.milestone >= DEMO_MILESTONES.length - 2;
    default:
      return false;
  }
}

export function canReach(state: DemoState, target: number): boolean {
  if (target < 0 || target >= DEMO_STEPS.length) return false;
  for (let index = 0; index < target; index += 1) if (!stepComplete(state, index)) return false;
  return true;
}

export function demoReducer(state: DemoState, action: DemoAction): DemoState {
  switch (action.type) {
    case 'setCraft':
      if (action.craftId === state.craftId) return state;
      // A new craft is a new request: earlier offers and progress no longer apply.
      return {
        ...state,
        craftId: action.craftId,
        decisions: pendingDecisions(),
        milestone: -1,
        step: Math.min(state.step, 1),
      };
    case 'setName':
      return { ...state, projectName: action.name.slice(0, NAME_MAX) };
    case 'setQuantity': {
      const quantity = clampQuantity(action.quantity);
      if (quantity === state.quantity) return state;
      return { ...state, quantity, milestone: -1, step: Math.min(state.step, 2) };
    }
    case 'setWeeks': {
      const deliveryWeeks = clampWeeks(action.weeks);
      if (deliveryWeeks === state.deliveryWeeks) return state;
      return { ...state, deliveryWeeks, milestone: -1, step: Math.min(state.step, 1) };
    }
    case 'decide':
      if (!(action.artisaneId in state.decisions)) return state;
      return {
        ...state,
        decisions: { ...state.decisions, [action.artisaneId]: action.decision },
        milestone: -1,
        step: Math.min(state.step, 2),
      };
    case 'goTo':
      return canReach(state, action.step) ? { ...state, step: action.step } : state;
    case 'next':
      return canReach(state, state.step + 1) ? { ...state, step: state.step + 1 } : state;
    case 'back':
      return state.step > 0 ? { ...state, step: state.step - 1 } : state;
    case 'advanceMilestone':
      if (state.milestone >= DEMO_MILESTONES.length - 1) return state;
      // The buyer's receipt confirmation is only possible on the delivered step.
      if (state.milestone >= DEMO_MILESTONES.length - 2 && DEMO_STEPS[state.step] !== 'delivered')
        return state;
      return { ...state, milestone: state.milestone + 1 };
    case 'reset':
      return initialDemoState();
    default:
      return state;
  }
}
