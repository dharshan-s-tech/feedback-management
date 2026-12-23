import { useQuery } from '@tanstack/react-query';
import { apiFetch } from './api';

export interface AuthConfig {
  needs_setup: boolean;
  setup_token_required: boolean;
  allow_client_signup: boolean;
  allow_staff_signup: boolean;
  password_min_length: number;
}

// Sign-up and password rules come from the server's settings
export const useAuthConfig = () =>
  useQuery({ queryKey: ['auth-config'], queryFn: () => apiFetch<AuthConfig>('/auth/setup-status') });
