// Where product screens live for each audience (SDD §8.3).
export type CatalogueMode = 'public' | 'client' | 'agent';

export const productPaths = (mode: CatalogueMode) => {
  const base = mode === 'public' ? '/products' : `/${mode}/products`;
  return {
    list: base,
    details: (id: string) => `${base}/${id}`,
    quote: (id: string) =>
      mode === 'public' ? `/login?next=${encodeURIComponent(`/client/products/${id}/quote`)}` : `${base}/${id}/quote`,
  };
};
