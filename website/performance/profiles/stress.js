export const stress = {
  vus: 15,
  executor: 'ramping-vus',
  stages: [
    ['15s', 0.33],
    ['25s', 0.67],
    ['30s', 1],
    ['15s', 0],
  ],
};
