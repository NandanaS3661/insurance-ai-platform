// Profile form validation, mirroring Identity's rules (SDD §2.8 ID-11).
import { z } from 'zod';

const optional = (max: number) => z.string().trim().max(max, `At most ${max} characters`);

export const profileSchema = z.object({
  full_name: z.string().trim().min(2, 'At least 2 characters').max(120),
  phone: z
    .string()
    .trim()
    .refine((v) => v === '' || /^\+[1-9]\d{7,14}$/.test(v), 'Use international format, e.g. +919800000010'),
  date_of_birth: z
    .string()
    .refine((v) => v === '' || (/^\d{4}-\d{2}-\d{2}$/.test(v) && new Date(v) < new Date()), 'Must be a past date'),
  address_line1: optional(200),
  address_line2: optional(200),
  city: optional(100),
  state: optional(100),
  postal_code: optional(20),
  country_code: z
    .string()
    .trim()
    .refine((v) => v === '' || /^[A-Za-z]{2}$/.test(v), 'Two-letter country code, e.g. IN'),
});
