import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { api, ApiError, setCsrfToken } from '@/lib/api'
import type { Me } from '@/lib/types'

export const ME_KEY = ['auth', 'me'] as const

async function fetchMe(): Promise<Me | null> {
  try {
    const me = await api<Me>('/auth/me')
    setCsrfToken(me.csrf_token)
    return me
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null
    throw e
  }
}

export function useSession() {
  return useQuery({ queryKey: ME_KEY, queryFn: fetchMe, staleTime: 60_000, retry: false })
}

export function useSetSession() {
  const qc = useQueryClient()
  return useCallback(
    (me: Me | null) => {
      if (me) setCsrfToken(me.csrf_token)
      else setCsrfToken('')
      qc.setQueryData(ME_KEY, me)
      if (!me) qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'auth' })
    },
    [qc],
  )
}

export function useCan() {
  const { data } = useSession()
  return useCallback((perm: string) => Boolean(data?.permissions.includes(perm)), [data])
}

const REMEMBER_KEY = 'vision.remembered-user'

/** "Recordar usuario" guarda solo el identificador en este dispositivo; nunca contraseñas ni tokens. */
export const rememberedUser = {
  get: () => {
    try {
      return localStorage.getItem(REMEMBER_KEY) ?? ''
    } catch {
      return ''
    }
  },
  set: (v: string | null) => {
    try {
      if (v) localStorage.setItem(REMEMBER_KEY, v)
      else localStorage.removeItem(REMEMBER_KEY)
    } catch {
      /* almacenamiento no disponible */
    }
  },
}
