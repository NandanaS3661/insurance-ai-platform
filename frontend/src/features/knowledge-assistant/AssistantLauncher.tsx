// Floating "Ask AI" button + side panel for the client portal. Add <AssistantLauncher /> once to ClientLayout.
// On a product page it passes the product id, so answers prefer that product's documents.
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import { Drawer, Fab, useMediaQuery, useTheme } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useMatch } from 'react-router-dom';
import type { ProductDetail } from '../../types/products';
import { ChatPanel } from './ChatPanel';

export function AssistantLauncher() {
  const [open, setOpen] = useState(false);
  const theme = useTheme();
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'));
  const nested = useMatch('/client/products/:productId/*');
  const exact = useMatch('/client/products/:productId');
  const productId = (nested ?? exact)?.params.productId ?? null;
  const queryClient = useQueryClient();
  const productName = productId ? queryClient.getQueryData<ProductDetail>(['product', productId])?.name : null;

  return (
    <>
      {!open && (
        <Fab
          variant="extended"
          color="primary"
          onClick={() => setOpen(true)}
          aria-label="Ask the insurance assistant"
          sx={{ position: 'fixed', right: 24, bottom: 24, zIndex: (t) => t.zIndex.drawer - 1, gap: 1, boxShadow: 6 }}
        >
          <AutoAwesomeIcon />
          Ask AI
        </Fab>
      )}
      <Drawer
        anchor="right"
        open={open}
        onClose={() => setOpen(false)}
        slotProps={{ paper: { sx: { width: fullScreen ? '100%' : 440 }, 'aria-labelledby': 'assistant-title' } }}
        ModalProps={{ keepMounted: true }}
        // Above the app bar (which sits above the navigation drawer), so the panel header is never covered.
        sx={{ zIndex: (t) => t.zIndex.modal }}
      >
        <ChatPanel productId={productId} productName={productName} onClose={() => setOpen(false)} />
      </Drawer>
    </>
  );
}
