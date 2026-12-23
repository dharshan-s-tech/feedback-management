// Permissions that open a page. The sidebar and the route guards both read this list.
export const PAGE_PERMISSIONS = {
  admin: ['project:create', 'taxonomy:manage'],
  people: ['user:manage', 'team:manage'],
  settings: ['status:manage', 'role:manage', 'email_route:manage', 'audit:view', 'email_log:view'],
};
