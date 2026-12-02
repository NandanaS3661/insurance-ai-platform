import { AppBar, Box, Button, Container, Toolbar, Typography } from '@mui/material';
import { Link as RouterLink, Outlet } from 'react-router-dom';
import { useAuth } from '../../hooks/useAuth';
import { ROLE_HOME } from '../../routes/paths';

export function PublicLayout() {
  const { user } = useAuth();
  return (
    <Box sx={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <AppBar position="static" color="primary">
        <Toolbar>
          <Typography
            variant="h6"
            component={RouterLink}
            to="/"
            sx={{ flexGrow: 1, color: 'inherit', textDecoration: 'none', fontWeight: 700 }}
          >
            Insurance Platform
          </Typography>
          <Button color="inherit" component={RouterLink} to="/products" sx={{ mr: 1 }}>
            Products
          </Button>
          {user ? (
            <Button color="inherit" component={RouterLink} to={ROLE_HOME[user.role]}>
              My account
            </Button>
          ) : (
            <Button color="inherit" component={RouterLink} to="/login">
              Log in
            </Button>
          )}
        </Toolbar>
      </AppBar>
      <Container component="main" maxWidth="lg" sx={{ py: 4, flexGrow: 1 }}>
        <Outlet />
      </Container>
      <Box component="footer" sx={{ py: 2, textAlign: 'center', color: 'text.secondary' }}>
        <Typography variant="caption">Demonstration system — synthetic data only.</Typography>
      </Box>
    </Box>
  );
}
