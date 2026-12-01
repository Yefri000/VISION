export type RoleRef = { id: string; code: string; name: string }

export type User = {
  id: string
  username: string
  email: string
  full_name: string
  role: RoleRef
  status: 'active' | 'disabled'
  must_change_password: boolean
  created_at: string
  last_login_at: string | null
}

export type Me = {
  user: User
  permissions: string[]
  csrf_token: string
  must_change_password: boolean
}

export type Page<T> = { items: T[]; total: number; page: number; page_size: number }

export type Role = {
  id: string
  code: string
  name: string
  description: string
  permissions: string[]
  user_count: number
}

export type Permission = { code: string; module: string; description: string; is_sensitive: boolean }

export type Override = { permission: string; effect: 'grant' | 'deny'; reason: string; created_at?: string }

export type UserPermissions = { role_permissions: string[]; overrides: Override[]; effective: string[] }
