import { account } from './account';
import { auth } from './auth';
import { common } from './common';
import { errors } from './errors';
import { landing } from './landing';
import { landingV2 } from './landing-v2';
import { market } from './market';
import { orders } from './orders';
import { shell } from './shell';
import type { Table } from './types';
import { ui } from './ui';
import { identity } from './identity';
import { women } from './women';

/** Every translation table; add a new area's table here. */
export const tables: Record<string, Table> = {
  common,
  shell,
  ui,
  landing,
  landingV2,
  auth,
  orders,
  market,
  errors,
  account,
  identity,
  women,
};
