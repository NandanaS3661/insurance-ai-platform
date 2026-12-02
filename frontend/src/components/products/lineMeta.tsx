import DirectionsCarIcon from '@mui/icons-material/DirectionsCar';
import FavoriteIcon from '@mui/icons-material/Favorite';
import HomeIcon from '@mui/icons-material/Home';
import LocalHospitalIcon from '@mui/icons-material/LocalHospital';
import type { ReactElement } from 'react';
import type { ProductLine } from '../../types/products';

export const LINE_META: Record<ProductLine, { label: string; icon: ReactElement; gradient: string; color: string }> = {
  HEALTH: {
    label: 'Health',
    icon: <LocalHospitalIcon />,
    gradient: 'linear-gradient(135deg, #0f766e 0%, #14b8a6 100%)',
    color: '#0f766e',
  },
  LIFE: {
    label: 'Life',
    icon: <FavoriteIcon />,
    gradient: 'linear-gradient(135deg, #9d174d 0%, #db2777 100%)',
    color: '#9d174d',
  },
  MOTOR: {
    label: 'Motor',
    icon: <DirectionsCarIcon />,
    gradient: 'linear-gradient(135deg, #0b4f8a 0%, #2563eb 100%)',
    color: '#0b4f8a',
  },
  HOME: {
    label: 'Home',
    icon: <HomeIcon />,
    gradient: 'linear-gradient(135deg, #92400e 0%, #d97706 100%)',
    color: '#92400e',
  },
};
