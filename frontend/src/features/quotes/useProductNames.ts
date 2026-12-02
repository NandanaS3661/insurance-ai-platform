import { useQuery } from '@tanstack/react-query';
import { listProducts } from '../../services/products';

/** id → product name for labelling quotes (catalogue is small; one page of 100 covers it). */
export function useProductNames(): Record<string, string> {
  const q = useQuery({
    queryKey: ['products', 'names'],
    queryFn: () => listProducts({ page_size: 100 }),
    staleTime: 5 * 60_000,
  });
  return Object.fromEntries((q.data?.items ?? []).map((p) => [p.id, p.name]));
}
