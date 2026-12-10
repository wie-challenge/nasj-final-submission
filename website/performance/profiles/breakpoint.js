export const breakpoint = {
  vus: 30,
  executor: 'ramping-vus',
  stages: [
    ['30s', 0.2],
    ['30s', 0.4],
    ['30s', 0.6],
    ['30s', 0.8],
    ['30s', 1],
    ['30s', 1],
  ],
};
