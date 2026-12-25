import { useQuery } from '@tanstack/react-query';
import { apiFetch } from './api';
import { Choice } from './options';

export interface AuthConfig {
  needs_setup: boolean;
  setup_token_required: boolean;
  signup_types: Choice[];
  password_min_length: number;
  password_min_distinct: number;
  two_factor_available: boolean;
}

// Sign-up and password rules come from the server's settings
export const useAuthConfig = () =>
  useQuery({ queryKey: ['auth-config'], queryFn: () => apiFetch<AuthConfig>('/auth/setup-status') });

export const usePasswordRule = () => {
  const { data } = useAuthConfig();
  return {
    minLength: data?.password_min_length,
    minDistinct: data?.password_min_distinct,
    hint: data ? `at least ${data.password_min_length} characters, ${data.password_min_distinct} of them different` : '',
  };
};
