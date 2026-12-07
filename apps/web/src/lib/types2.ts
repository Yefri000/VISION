export type Category = { id: string; code: string; name: string; requires_unit: boolean; is_visitor: boolean }

export type GroupRef = { id: string; name: string; academic_year: number; unit_id: string; unit_name: string }

export type Person = {
  id: string
  first_names: string
  last_names: string
  full_name: string
  institutional_code: string | null
  document_type: 'ci' | 'passport' | 'other'
  document_masked: string
  category: Category
  status: 'active' | 'inactive' | 'suspended'
  status_reason: string | null
  notes: string | null
  primary_photo_id: string | null
  face_references: number
  group: GroupRef | null
  inside: boolean | null
  created_at: string
}

export type Photo = { id: string; width: number; height: number; created_at: string; has_reference: boolean; quality: number | null }

export type Unit = { id: string; code: string; name: string; description: string; is_active: boolean; residents: number; groups: number }

export type Group = { id: string; unit_id: string; unit_name: string; name: string; academic_year: number; is_active: boolean; residents: number }

export type AccessPoint = {
  id: string
  code: string
  name: string
  location: string
  type: 'pedestrian' | 'vehicular'
  is_active: boolean
  dedupe_seconds: number | null
  cameras: number
}

export type CrossingLine = { a: [number, number]; b: [number, number]; entry: 'left' | 'right' }

export type Camera = {
  id: string
  name: string
  access_point_id: string
  access_point_name: string
  kind: 'rtsp' | 'usb' | 'file'
  source_display: string
  location: string
  crossing_line: CrossingLine
  processing_fps: number
  trigger_mode: 'line' | 'detection'
  is_enabled: boolean
  status: 'online' | 'offline' | 'degraded' | 'disabled' | 'unknown'
  last_seen_at: string | null
  last_error: string | null
}

export type Movement = {
  id: string
  person_id: string | null
  person_name: string | null
  category: string | null
  direction: 'in' | 'out'
  occurred_at: string
  access_point_id: string
  access_point_name: string
  camera_name: string | null
  identification_result: string
  authorization_result: string
  authorization_reason: string | null
  source: 'automatic' | 'manual'
  note: string | null
  evidence_id: string | null
  expires_at: string
}

export type Alert = {
  id: string
  number: number
  type: string
  priority: 'critical' | 'high' | 'medium' | 'low'
  status: string
  description: string
  person_id: string | null
  person_name: string | null
  access_point_name: string | null
  camera_name: string | null
  recognition_event_id: string | null
  evidence_id: string | null
  assigned_to: string | null
  assigned_name: string | null
  created_at: string
  resolved_at: string | null
  actions?: { actor_label: string; action: string; comment: string | null; created_at: string }[]
}

export type RecognitionEvent = {
  id: string
  camera_name: string | null
  access_point_name: string | null
  first_seen_at: string
  last_seen_at: string
  candidate_person_id: string | null
  candidate_name: string | null
  similarity: number | null
  quality: number | null
  frames: number
  result: string
  person_status_at_event: string | null
  crossed_line: boolean
  direction: 'in' | 'out' | null
  evidence_id: string | null
  review_status: 'none' | 'pending' | 'confirmed' | 'rejected'
}

export type VisitAuthorization = {
  id: string
  visitor_person_id: string
  visitor_name: string
  host_person_id: string | null
  host_name: string | null
  reason: string
  valid_from: string
  valid_until: string
  daily_start: string | null
  daily_end: string | null
  weekdays: number[] | null
  access_point_ids: string[]
  status: 'active' | 'revoked' | 'expired' | 'scheduled'
  revoke_reason: string | null
  created_at: string
}
