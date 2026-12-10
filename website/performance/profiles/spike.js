export const spike = {
  vus: 20,
  executor: 'ramping-vus',
  stages: [
    ['15s', 0.1],
    ['1s', 1],
    ['20s', 1],
    ['1s', 0.1],
    ['15s', 0.1],
  ],
};
