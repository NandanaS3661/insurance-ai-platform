// Shared application shell (SDD §8.5 AppShell): header, role navigation, user menu, sign out.
import LogoutIcon from '@mui/icons-material/Logout';
import MenuIcon from '@mui/icons-material/Menu';
import {
  AppBar,
  Avatar,
  Button,
  Box,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Snackbar,
  Toolbar,
  Tooltip,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material';
import { useState, type ReactNode } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../../hooks/useAuth';
import { ROLE_HOME } from '../../routes/paths';

export interface NavItem {
  label: string;
  to: string;
  end?: boolean;
  icon?: ReactNode;
}

const DRAWER_WIDTH = 240;

export function AppShell({ title, nav, children }: { title: string; nav: NavItem[]; children: ReactNode }) {
  const theme = useTheme();
  const desktop = useMediaQuery(theme.breakpoints.up('md'));
  const [open, setOpen] = useState(false);
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const notAllowed = Boolean((location.state as { notAllowed?: boolean } | null)?.notAllowed);

  const navList = (
    <List component="nav" aria-label={`${title} navigation`}>
      {nav.map((item) => (
        <ListItemButton
          key={item.to}
          component={NavLink}
          to={item.to}
          end={item.end}
          onClick={() => setOpen(false)}
          sx={{
            mx: 1,
            my: 0.25,
            borderRadius: 2,
            '&.active': {
              bgcolor: 'primary.main',
              color: 'primary.contrastText',
              '& .MuiListItemIcon-root': { color: 'inherit' },
            },
          }}
        >
          {item.icon && <ListItemIcon sx={{ minWidth: 38 }}>{item.icon}</ListItemIcon>}
          <ListItemText primary={item.label} slotProps={{ primary: { sx: { fontWeight: 500 } } }} />
        </ListItemButton>
      ))}
    </List>
  );

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <AppBar position="fixed" sx={{ zIndex: theme.zIndex.drawer + 1 }}>
        <Toolbar>
          {!desktop && (
            <IconButton color="inherit" edge="start" aria-label="Open navigation" onClick={() => setOpen(true)}>
              <MenuIcon />
            </IconButton>
          )}
          <Typography variant="h6" component="div" sx={{ flexGrow: 1, fontWeight: 700 }}>
            Insurance Platform
            <Typography component="span" sx={{ ml: 1, opacity: 0.75, fontWeight: 400 }}>
              · {title}
            </Typography>
          </Typography>
          {user && (
            <Button
              color="inherit"
              component={NavLink}
              to={`${ROLE_HOME[user.role]}/profile`}
              startIcon={
                <Avatar sx={{ width: 28, height: 28, fontSize: 14, bgcolor: 'rgba(255,255,255,.25)' }}>
                  {user.full_name.slice(0, 1).toUpperCase()}
                </Avatar>
              }
              sx={{ mr: 1, textTransform: 'none', display: { xs: 'none', sm: 'inline-flex' } }}
            >
              {user.full_name}
            </Button>
          )}
          <Tooltip title="Sign out">
            <IconButton
              color="inherit"
              aria-label="Sign out"
              onClick={async () => {
                await logout();
                navigate('/login', { replace: true });
              }}
            >
              <LogoutIcon />
            </IconButton>
          </Tooltip>
        </Toolbar>
      </AppBar>
      <Drawer
        variant={desktop ? 'permanent' : 'temporary'}
        open={desktop || open}
        onClose={() => setOpen(false)}
        sx={{ width: DRAWER_WIDTH, flexShrink: 0, '& .MuiDrawer-paper': { width: DRAWER_WIDTH } }}
      >
        <Toolbar />
        {navList}
      </Drawer>
      <Box component="main" sx={{ flexGrow: 1, p: { xs: 2, md: 3 }, minWidth: 0 }}>
        <Toolbar />
        {children}
      </Box>
      <Snackbar
        open={notAllowed}
        autoHideDuration={5000}
        message="You don't have access to that page."
        onClose={() => navigate(location.pathname, { replace: true, state: null })}
      />
    </Box>
  );
}
