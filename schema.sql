-- Esquema de FEDESO para PostgreSQL (Neon).
-- Se puede ejecutar varias veces: usa IF NOT EXISTS.

CREATE TABLE IF NOT EXISTS usuarios (
    usuario      text PRIMARY KEY,                       -- cédula, en minúsculas
    contrasena   text NOT NULL,                          -- hash pbkdf2_sha256$... (nunca texto plano)
    nombre       text NOT NULL DEFAULT '',
    rol          text NOT NULL DEFAULT 'asociado'
                 CHECK (rol IN ('asociado', 'admin')),
    foto         text NOT NULL DEFAULT ''                -- foto de perfil como data URL (vacío = silueta)
);

-- Para bases creadas antes de existir la columna foto:
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS foto text NOT NULL DEFAULT '';
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS debe_cambiar boolean NOT NULL DEFAULT false;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS correo text NOT NULL DEFAULT '';
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS recup_hash text NOT NULL DEFAULT '';
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS recup_expira timestamptz;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS recup_intentos integer NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS prestamos (
    usuario      text PRIMARY KEY REFERENCES usuarios(usuario) ON DELETE CASCADE,
    monto        numeric(16,2) NOT NULL,
    plazo        integer NOT NULL CHECK (plazo > 0),
    tasa_mv      numeric(12,10) NOT NULL,                -- tasa mensual como fracción (0.0069865 = 0,69865 %)
    cuota        numeric(16,2) NOT NULL,
    creado_en    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cuotas (
    id           bigserial PRIMARY KEY,
    usuario      text NOT NULL REFERENCES usuarios(usuario) ON DELETE CASCADE,
    cuota_num    integer NOT NULL CHECK (cuota_num >= 0), -- 0 = desembolso
    mes_anio     text NOT NULL DEFAULT '',
    intereses    numeric(16,2) NOT NULL DEFAULT 0,
    capital      numeric(16,2) NOT NULL DEFAULT 0,
    saldo        numeric(16,2) NOT NULL DEFAULT 0,
    estado       text NOT NULL DEFAULT 'Pendiente',
    UNIQUE (usuario, cuota_num)
);

CREATE TABLE IF NOT EXISTS comprobantes (
    id              bigserial PRIMARY KEY,
    usuario         text NOT NULL REFERENCES usuarios(usuario) ON DELETE CASCADE,
    nombre          text NOT NULL DEFAULT '',
    mes_cuota       text NOT NULL,                        -- texto de la cuota que se notifica
    fecha_subida    timestamptz NOT NULL DEFAULT now(),
    nombre_archivo  text NOT NULL DEFAULT 'Sin comprobante',
    tipo_archivo    text NOT NULL DEFAULT 'text/plain',
    archivo_b64     text NOT NULL DEFAULT '',
    observaciones   text NOT NULL DEFAULT '',
    estado          text NOT NULL DEFAULT 'Pendiente'     -- Pendiente | Aprobado
);

CREATE TABLE IF NOT EXISTS solicitudes (
    id                 bigserial PRIMARY KEY,
    usuario            text NOT NULL REFERENCES usuarios(usuario) ON DELETE CASCADE,
    nombre             text NOT NULL DEFAULT '',
    linea_credito      text NOT NULL,
    valor_solicitado   numeric(16,2) NOT NULL CHECK (valor_solicitado > 0),
    numero_cuotas      integer NOT NULL CHECK (numero_cuotas > 0),
    fecha_solicitud    timestamptz NOT NULL DEFAULT now(),
    estado             text NOT NULL DEFAULT 'Pendiente'
);

CREATE INDEX IF NOT EXISTS idx_cuotas_usuario ON cuotas (usuario);
CREATE INDEX IF NOT EXISTS idx_comprobantes_estado ON comprobantes (estado);
CREATE INDEX IF NOT EXISTS idx_solicitudes_estado ON solicitudes (estado);

-- Aportes mensuales: el ahorro de cada asociado es la suma de sus aportes.
CREATE TABLE IF NOT EXISTS aportes (
    usuario      text NOT NULL REFERENCES usuarios(usuario) ON DELETE CASCADE,
    anio         integer NOT NULL,
    mes          integer NOT NULL CHECK (mes BETWEEN 1 AND 12),
    valor        numeric(16,2) NOT NULL CHECK (valor >= 0),
    PRIMARY KEY (usuario, anio, mes)
);

ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS codeudor text NOT NULL DEFAULT '';
ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS ahorro numeric(16,2) NOT NULL DEFAULT 0;
ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS saldo_cancelar numeric(16,2) NOT NULL DEFAULT 0;

-- Créditos cancelados por un retanqueo (se conserva el plan anterior).
CREATE TABLE IF NOT EXISTS prestamos_historial (
    id           bigserial PRIMARY KEY,
    usuario      text NOT NULL,
    monto        numeric(16,2) NOT NULL,
    plazo        integer NOT NULL,
    tasa_mv      numeric(12,10) NOT NULL,
    cuota        numeric(16,2) NOT NULL,
    cancelado_en timestamptz NOT NULL DEFAULT now(),
    motivo       text NOT NULL DEFAULT '',
    plan_json    text NOT NULL DEFAULT '[]'
);
