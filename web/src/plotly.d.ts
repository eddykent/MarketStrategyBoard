// Plotly's finance bundle ships without TypeScript types. We only use these three calls.
declare module "plotly.js-finance-dist-min" {
  const Plotly: {
    react(el: HTMLElement, data: object[], layout: object, config?: object): Promise<unknown>;
    purge(el: HTMLElement): void;
    Plots: { resize(el: HTMLElement): void };
  };
  export default Plotly;
}
