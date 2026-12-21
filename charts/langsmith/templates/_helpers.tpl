{{/*
Expand the name of the chart.
*/}}
{{- define "langsmith.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "langsmith.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "langsmith.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "langsmith.labels" -}}
{{- if .Values.commonLabels }}
{{ toYaml .Values.commonLabels }}
{{- end }}
helm.sh/chart: {{ include "langsmith.chart" . }}
{{ include "langsmith.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Common annotations
*/}}
{{- define "langsmith.annotations" -}}
{{- if .Values.commonAnnotations }}
{{ toYaml .Values.commonAnnotations }}
{{- end }}
helm.sh/chart: {{ include "langsmith.chart" . }}
{{ include "langsmith.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Common pod annotations
*/}}
{{- define "langsmith.commonPodAnnotations" -}}
{{- if .Values.commonPodAnnotations }}
{{ toYaml .Values.commonPodAnnotations }}
{{- end }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "langsmith.selectorLabels" -}}
app.kubernetes.io/name: {{ include "langsmith.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Name of the secret containing the secrets for this chart. This can be overridden by a secrets file created by
the user or some other secret provisioning mechanism
*/}}
{{- define "langsmith.secretsName" -}}
{{- if .Values.config.existingSecretName }}
{{- .Values.config.existingSecretName }}
{{- else }}
{{- include "langsmith.fullname" . }}-secrets
{{- end }}
{{- end }}

{{/*
Name of the secret containing the secrets for postgres. This can be overridden by a secrets file created by
the user or some other secret provisioning mechanism
*/}}
{{- define "langsmith.postgresSecretsName" -}}
{{- if .Values.postgres.external.existingSecretName }}
{{- .Values.postgres.external.existingSecretName }}
{{- else }}
{{- include "langsmith.fullname" . }}-postgres
{{- end }}
{{- end }}

{{/*
Namespaced VolumeSnapshot used as the in-chart Postgres dataSource.
*/}}
{{- define "langsmith.postgres.volumeSnapshotName" -}}
{{- printf "%s-postgres" (include "langsmith.fullname" .) -}}
{{- end }}

{{/*
Cluster-scoped VolumeSnapshotContent. Includes the release namespace because
the content name must be unique across installs that share a fullname.
*/}}
{{- define "langsmith.postgres.volumeSnapshotContentName" -}}
{{- printf "%s-%s" (include "langsmith.postgres.volumeSnapshotName" .) .Release.Namespace | trunc 253 | trimSuffix "-" -}}
{{- end }}

{{/*
Name of the secret containing the secrets for redis. This can be overridden by a secrets file created by
the user or some other secret provisioning mechanism
*/}}
{{- define "langsmith.redisSecretsName" -}}
{{- if .Values.redis.external.existingSecretName }}
{{- .Values.redis.external.existingSecretName }}
{{- else }}
{{- include "langsmith.fullname" . }}-redis
{{- end }}
{{- end }}

{{/*
"true" when the chart deploys RustFS for blob storage: config.blobStorage is not external, either explicitly
(config.blobStorage.external.enabled) or by having a bucket or Azure container configured.
*/}}
{{- define "langsmith.blobStorage.bundled" -}}
{{- $blobStorage := .Values.config.blobStorage -}}
{{- if or (dig "external" "enabled" false $blobStorage) $blobStorage.bucketName $blobStorage.azureStorageContainerName -}}
false
{{- else -}}
true
{{- end -}}
{{- end }}

{{/*
Name of the secret holding the in-chart RustFS credentials.
*/}}
{{- define "langsmith.rustfsSecretsName" -}}
{{- if .Values.rustfs.existingSecretName }}
{{- .Values.rustfs.existingSecretName }}
{{- else }}
{{- include "langsmith.fullname" . }}-{{ .Values.rustfs.name }}
{{- end }}
{{- end }}

{{- define "langsmith.rustfsUrl" -}}
{{- printf "http://%s-%s.%s.svc.%s:%v" (include "langsmith.fullname" .) .Values.rustfs.name (.Values.namespace | default .Release.Namespace) .Values.clusterDomain .Values.rustfs.service.port }}
{{- end }}

{{/*
The blob storage settings the application uses, as YAML: config.blobStorage, or the in-chart RustFS when it is bundled.
*/}}
{{- define "langsmith.blobStorage.config" -}}
{{- $blobStorage := deepCopy .Values.config.blobStorage -}}
{{- if eq (include "langsmith.blobStorage.bundled" .) "true" -}}
{{- $_ := set $blobStorage "engine" "S3" -}}
{{- $_ := set $blobStorage "bucketName" .Values.rustfs.bucketName -}}
{{- $_ := set $blobStorage "apiURL" (include "langsmith.rustfsUrl" .) -}}
{{- $_ := set $blobStorage "s3UsePathStyle" true -}}
{{- $_ := set $blobStorage "kmsEncryptionEnabled" false -}}
{{- $_ := set $blobStorage "kmsKeyArn" "" -}}
{{- end -}}
{{- toYaml $blobStorage -}}
{{- end }}

{{/*
secretKeyRef fields for an S3 credential. Pass (dict "root" $ "key" "accessKey") or (dict "root" $ "key" "secretKey").
*/}}
{{- define "langsmith.blobStorage.secretKeyRef" -}}
{{- $root := .root -}}
{{- if eq (include "langsmith.blobStorage.bundled" $root) "true" -}}
name: {{ include "langsmith.rustfsSecretsName" $root }}
key: {{ ternary $root.Values.rustfs.accessKeySecretKey $root.Values.rustfs.secretKeySecretKey (eq .key "accessKey") }}
{{- else -}}
name: {{ include "langsmith.secretsName" $root }}
key: {{ ternary "blob_storage_access_key" "blob_storage_access_key_secret" (eq .key "accessKey") }}
optional: true
{{- end -}}
{{- end }}

{{/*
Name of the secret containing the secrets for clickhouse. This can be overridden by a secrets file created by
the user or some other secret provisioning mechanism
*/}}
{{- define "langsmith.clickhouseSecretsName" -}}
{{- if .Values.clickhouse.external.existingSecretName }}
{{- .Values.clickhouse.external.existingSecretName }}
{{- else }}
{{- include "langsmith.fullname" . }}-clickhouse
{{- end }}
{{- end }}

{{/* Include these env vars if they aren't defined in .Values.commonEnv */}}
{{- define "langsmith.conditionalEnvVars" -}}
- name: X_SERVICE_AUTH_JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: api_key_salt
      optional: {{ .Values.config.disableSecretCreation }}
{{- end }}
{{- define "langsmith.conditionalEnvVarsResolved" -}}
  {{- $commonEnvKeys := list -}}
  {{- range $i, $commonEnvVar := .Values.commonEnv -}}
    {{- $commonEnvKeys = append $commonEnvKeys $commonEnvVar.name -}}
  {{- end -}}

  {{- $resolvedEnvVars := list -}}
  {{- range $i, $envVar := include "langsmith.conditionalEnvVars" . | fromYamlArray }}
    {{- if not (has $envVar.name $commonEnvKeys) }}
      {{- $resolvedEnvVars = append $resolvedEnvVars $envVar -}}
    {{- end }}
  {{- end }}

  {{- if gt (len $resolvedEnvVars) 0 -}}
    {{ $resolvedEnvVars | toYaml }}
  {{- end -}}
{{- end }}


{{/*
Template for merging commonPodSecurityContext with component-specific podSecurityContext.
Component-specific values take precedence over common values.
Usage: {{ include "langsmith.podSecurityContext" (dict "Values" .Values "componentSecurityContext" .Values.backend.deployment.podSecurityContext) }}
*/}}
{{- define "langsmith.podSecurityContext" -}}
{{- $merged := merge .componentSecurityContext .Values.commonPodSecurityContext -}}
{{- toYaml $merged -}}
{{- end -}}

{{/*
Returns "true" when pods that pin user and group IDs must leave them out so OpenShift can assign them
from the namespace range (restricted-v2 SCC). See openshift.adaptSecurityContext in values.yaml.
auto checks .Capabilities, which lists the cluster's APIs only when Helm reads them from the cluster (helm install
and helm upgrade, also with --dry-run on Helm 3 and --dry-run=server on Helm 4, and Argo CD). helm template and
--dry-run=client on Helm 4 do not, so auto renders the IDs there; use force or --api-versions security.openshift.io/v1.
force on a cluster that does not assign IDs leaves RustFS unable to start (its image names its user, which
runAsNonRoot cannot check) and SmithDB unable to write to its volumes.
Usage: {{ if include "langsmith.openshift.adaptSecurityContext" . }}
*/}}
{{- define "langsmith.openshift.adaptSecurityContext" -}}
{{- $mode := dig "adaptSecurityContext" "auto" (.Values.openshift | default dict) | toString -}}
{{- if not (has $mode (list "auto" "force" "disabled")) -}}
{{- fail (printf "openshift.adaptSecurityContext must be auto, force, or disabled, not %q" $mode) -}}
{{- end -}}
{{- if or (eq $mode "force") (and (eq $mode "auto") (.Capabilities.APIVersions.Has "security.openshift.io/v1")) -}}
true
{{- end -}}
{{- end -}}

{{/*
Renders a pod security context. Set mergeCommon to merge commonPodSecurityContext under the component
context (component values take precedence). Set mergeCommonOnOpenShift to merge it only when
langsmith.openshift.adaptSecurityContext is true. SmithDB uses this: its image names its user instead of a
numeric UID, so a common runAsNonRoot without runAsUser would stop it from starting, but on OpenShift the
SCC always assigns a numeric UID. When langsmith.openshift.adaptSecurityContext is true, runAsUser,
runAsGroup, and fsGroup are left out. Inputs are copied, so .Values is never changed. A null context that
stays empty renders as null, as toYaml did before, so the rendered pod template (and Job names) do not change.
Usage: {{ include "langsmith.openshift.podSecurityContext" (dict "root" $ "context" .Values.smithdb.query.deployment.podSecurityContext "mergeCommonOnOpenShift" true) }}
*/}}
{{- define "langsmith.openshift.podSecurityContext" -}}
{{- $context := deepCopy (.context | default dict) -}}
{{- $adapt := include "langsmith.openshift.adaptSecurityContext" .root -}}
{{- if or .mergeCommon (and .mergeCommonOnOpenShift $adapt) -}}
{{- $context = merge $context (deepCopy (.root.Values.commonPodSecurityContext | default dict)) -}}
{{- end -}}
{{- if $adapt -}}
{{- $context = omit $context "runAsUser" "runAsGroup" "fsGroup" -}}
{{- end -}}
{{- if and (kindIs "invalid" .context) (empty $context) -}}
{{- toYaml .context -}}
{{- else -}}
{{- toYaml $context -}}
{{- end -}}
{{- end -}}

{{/*
Renders a container security context. When langsmith.openshift.adaptSecurityContext is true,
runAsUser and runAsGroup are left out. A null context that stays empty renders as null.
Usage: {{ include "langsmith.openshift.containerSecurityContext" (dict "root" $ "context" .Values.smithdb.query.deployment.securityContext) }}
*/}}
{{- define "langsmith.openshift.containerSecurityContext" -}}
{{- $context := deepCopy (.context | default dict) -}}
{{- if include "langsmith.openshift.adaptSecurityContext" .root -}}
{{- $context = omit $context "runAsUser" "runAsGroup" -}}
{{- end -}}
{{- if and (kindIs "invalid" .context) (empty $context) -}}
{{- toYaml .context -}}
{{- else -}}
{{- toYaml $context -}}
{{- end -}}
{{- end -}}

{{/*
Returns the SCC from openshift.requiredSCC, or "" when it is empty. Fails when it is not a string.
Usage: {{ include "langsmith.openshift.requiredSCC" . }}
*/}}
{{- define "langsmith.openshift.requiredSCC" -}}
{{- $scc := (.Values.openshift | default dict).requiredSCC | default "" -}}
{{- if not (kindIs "string" $scc) -}}
{{- fail (printf "openshift.requiredSCC must be a string, such as restricted-v2, or empty, not %v" $scc) -}}
{{- end -}}
{{- $scc -}}
{{- end -}}

{{/*
Renders the pod annotation openshift.io/required-scc when langsmith.openshift.adaptSecurityContext is true
and openshift.requiredSCC is set. OpenShift 4.14 and later then admit the pod only with that SCC. Without it,
a higher-priority SCC that the service account may use, such as anyuid, wins over restricted-v2. anyuid
assigns no user ID or fsGroup, so pods that left their IDs out would not start or could not write to their
volumes. Renders nothing when commonPodAnnotations or the component's annotations already set the key, so
users can choose another SCC and the key is never duplicated.
Usage: {{- with include "langsmith.openshift.podAnnotations" (dict "root" $ "annotations" .Values.smithdb.query.deployment.annotations) }}{{ . | nindent 8 }}{{- end }}
Use with, not a bare include, so that nothing (not even an empty line) is rendered when there is no annotation:
the Job names hash their rendered pod template.
*/}}
{{- define "langsmith.openshift.podAnnotations" -}}
{{- $key := "openshift.io/required-scc" -}}
{{- $scc := include "langsmith.openshift.requiredSCC" .root -}}
{{- if and $scc (include "langsmith.openshift.adaptSecurityContext" .root) -}}
{{- if not (or (hasKey (.root.Values.commonPodAnnotations | default dict) $key) (hasKey (.annotations | default dict) $key)) -}}
{{ $key }}: {{ $scc | quote }}
{{- end -}}
{{- end -}}
{{- end -}}

{{/*
Common DNS configuration for all pods. When commonDnsConfig is set, it will be applied to all pods.
*/}}
{{- define "langsmith.dnsConfig" -}}
{{- if .Values.commonDnsConfig }}
dnsConfig:
  {{- toYaml .Values.commonDnsConfig | nindent 2 }}
{{- end }}
{{- end }}

{{- define "langsmith.trajectoryEnabled" -}}
{{- and .Values.smithdb.enabled .Values.smithdb.langsmith.query.enabled -}}
{{- end -}}

{{/*
Allowed long-lived days as JSON. Fails at render time on values the backend refuses at startup.
*/}}
{{- define "langsmith.longlivedAllowedDays" -}}
{{- $days := .Values.config.ttl.longlivedAllowedDays -}}
{{- if gt (len $days) 10 -}}
{{- fail "config.ttl.longlivedAllowedDays accepts at most 10 values" -}}
{{- end -}}
{{- range $days -}}
{{- if lt (int .) 14 -}}
{{- fail (printf "config.ttl.longlivedAllowedDays: %v is below the 14-day minimum" .) -}}
{{- end -}}
{{- if gt (int .) 36500 -}}
{{- fail (printf "config.ttl.longlivedAllowedDays: %v is above the 36500-day maximum" .) -}}
{{- end -}}
{{- end -}}
{{- toJson $days -}}
{{- end -}}

{{/*
Template containing common environment variables that are used by several services.
*/}}
{{- define "langsmith.commonEnv" -}}
{{- with .Values.config.installationName }}
- name: LANGSMITH_INSTALLATION_NAME
  value: {{ . | quote }}
{{- end }}
{{- if eq (include "langsmith.trajectoryEnabled" .) "true" }}
- name: TRAJECTORY_BACKEND_SERVICE_URL
  value: "{{ include "langsmith.fullname" . }}-trajectory-backend:8086"
{{- end }}
- name: POSTGRES_DATABASE_URI
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.postgresSecretsName" . }}
      key: {{ .Values.postgres.external.connectionUrlSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
{{- if .Values.postgres.external.enabled }}
- name: POSTGRES_SCHEMA
  value: {{ .Values.postgres.external.schema | quote }}
- name: POSTGRES_TLS
  value: {{ .Values.postgres.external.customTls | quote }}
{{- if .Values.postgres.external.clientCert.secretName }}
- name: POSTGRES_TLS_CLIENT_CERT_PATH
  value: /etc/postgres/certs/client.crt
- name: POSTGRES_TLS_CLIENT_KEY_PATH
  value: /etc/postgres/certs/client.key
{{- end }}
{{- end }}
{{- if .Values.config.hostname }}
- name: LANGSMITH_URL
  value: {{ include "langsmith.frontendHostnameWithoutProtocol" . }}{{- with .Values.config.basePath }}/{{ . }}{{- end }}
- name: HOST_BACKEND_ENDPOINT_PUBLIC
  value: {{ .Values.config.hostname }}/api-host
{{- end }}
{{- if .Values.fleet.enabled }}
{{- $ns := .Values.namespace | default .Release.Namespace -}}
{{- $cd := .Values.clusterDomain -}}
{{- $fleetApi := printf "http://%s.%s.svc.%s:%v" (include "langsmith.agentFeatures.apiServerK8sServiceName" (dict "root" . "product" "fleet")) $ns $cd .Values.fleet.apiServer.service.httpPort }}
- name: LANGGRAPH_DEPLOYMENT_URL
  value: {{ $fleetApi | quote }}
{{- end }}
{{- if .Values.polly.enabled }}
- name: POLLY_DEPLOYMENT_URL
  value: {{ printf "http://%s.%s.svc.%s:%v" (include "langsmith.agentFeatures.apiServerK8sServiceName" (dict "root" . "product" "polly")) (.Values.namespace | default .Release.Namespace) .Values.clusterDomain .Values.polly.apiServer.service.httpPort | quote }}
{{- end }}
- name: FLEET_FEATURE_ENABLED
  value: {{ .Values.fleet.enabled | quote }}
- name: REDIS_CLUSTER_ENABLED
  value: {{ .Values.redis.external.cluster.enabled | quote }}
{{- if .Values.redis.external.cluster.enabled }}
{{- /* The cluster client seeds from REDIS_CLUSTER_DATABASE_URIS when set, else REDIS_DATABASE_URI.
       The node URI and password keys are deprecated, so the Secret may hold only the connection URL. */}}
- name: REDIS_DATABASE_URI
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.redisSecretsName" . }}
      key: {{ .Values.redis.external.connectionUrlSecretKey }}
      optional: true
- name: REDIS_CLUSTER_DATABASE_URIS
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.redisSecretsName" . }}
      key: {{ .Values.redis.external.cluster.nodeUrisSecretKey }}
      optional: true
- name: REDIS_CLUSTER_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.redisSecretsName" . }}
      key: {{ .Values.redis.external.cluster.passwordSecretKey }}
      optional: true
- name: REDIS_CLUSTER_USE_SSL_CONNECTION
  value: {{ .Values.redis.external.cluster.tlsEnabled | quote }}
{{- else }}
- name: REDIS_DATABASE_URI
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.redisSecretsName" . }}
      key: {{ .Values.redis.external.connectionUrlSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
- name: REDIS_CLUSTER_SAFE_MODE
  value: {{ .Values.redis.external.clusterSafeMode | quote }}
{{- end }}
{{- if .Values.redis.external.clientCert.secretName }}
- name: REDIS_TLS_CLIENT_CERT_PATH
  value: /etc/redis/certs/client.crt
- name: REDIS_TLS_CLIENT_KEY_PATH
  value: /etc/redis/certs/client.key
{{- end }}
{{- if .Values.postgres.external.iamAuthProvider }}
- name: POSTGRES_IAM_AUTH_PROVIDER
  value: {{ .Values.postgres.external.iamAuthProvider | quote }}
{{- end }}
{{- if .Values.redis.external.iamAuthProvider }}
- name: REDIS_IAM_AUTH_PROVIDER
  value: {{ .Values.redis.external.iamAuthProvider | quote }}
{{- end }}
{{- if .Values.clickhouse.enabled }}
- name: CLICKHOUSE_HYBRID
  value: {{ .Values.clickhouse.external.hybrid | quote }}
- name: CLICKHOUSE_DB
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.clickhouseSecretsName" . }}
      key: {{ .Values.clickhouse.external.databaseSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
- name: CLICKHOUSE_HOST
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.clickhouseSecretsName" . }}
      key: {{ .Values.clickhouse.external.hostSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
- name: CLICKHOUSE_PORT
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.clickhouseSecretsName" . }}
      key: {{ .Values.clickhouse.external.portSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
- name: CLICKHOUSE_NATIVE_PORT
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.clickhouseSecretsName" . }}
      key: {{ .Values.clickhouse.external.nativePortSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
- name: CLICKHOUSE_USER
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.clickhouseSecretsName" . }}
      key: {{ .Values.clickhouse.external.userSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
- name: CLICKHOUSE_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.clickhouseSecretsName" . }}
      key: {{ .Values.clickhouse.external.passwordSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
- name: CLICKHOUSE_TLS
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.clickhouseSecretsName" . }}
      key: {{ .Values.clickhouse.external.tlsSecretKey }}
      optional: {{ .Values.config.disableSecretCreation }}
{{- if .Values.clickhouse.external.clientCert.secretName }}
- name: CLICKHOUSE_TLS_CLIENT_CERT_PATH
  value: /etc/clickhouse/certs/client.crt
- name: CLICKHOUSE_TLS_CLIENT_KEY_PATH
  value: /etc/clickhouse/certs/client.key
{{- end }}
- name: CLICKHOUSE_CLUSTER
  value: {{ .Values.clickhouse.external.cluster | quote }}
{{- end }}
- name: LOG_LEVEL
  value: {{ .Values.config.logLevel | quote }}
{{- if .Values.config.oauth.enabled }}
- name: OAUTH_CLIENT_ID
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: oauth_client_id
      optional: {{ .Values.config.disableSecretCreation }}
- name: OAUTH_ISSUER_URL
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: oauth_issuer_url
      optional: {{ .Values.config.disableSecretCreation }}
{{- if eq .Values.config.authType "mixed" }}
- name: OAUTH_CLIENT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: oauth_client_secret
      optional: {{ .Values.config.disableSecretCreation }}
{{- end }}
{{- end }}
- name: LANGSMITH_LICENSE_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: langsmith_license_key
      optional: {{ .Values.config.disableSecretCreation }}
- name: API_KEY_SALT
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: api_key_salt
      optional: {{ .Values.config.disableSecretCreation }}
- name: BASIC_AUTH_ENABLED
  value: {{ .Values.config.basicAuth.enabled | quote }}
{{- if .Values.config.basicAuth.enabled }}
- name: BASIC_AUTH_JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: jwt_secret
      optional: {{ .Values.config.disableSecretCreation }}
{{- end }}
- name: RECOVERY_ADMIN_ENABLED
  value: {{ .Values.config.recoveryAdmin.enabled | quote }}
{{- if .Values.config.recoveryAdmin.enabled }}
- name: RECOVERY_ADMIN_EMAIL
  value: {{ .Values.config.recoveryAdmin.email | quote }}
- name: RECOVERY_ADMIN_PASSWORD_HASH
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: recovery_admin_password_hash
      optional: {{ .Values.config.disableSecretCreation }}
{{- end }}
- name: FF_ORG_CREATION_DISABLED
  value: {{ .Values.config.userOrgCreationDisabled | quote }}
- name: FF_PERSONAL_ORGS_DISABLED
  value: {{ .Values.config.personalOrgsDisabled | quote }}
{{- if .Values.config.ttl.enabled }}
- name: FF_TRACE_TIERS_ENABLED
  value: {{ .Values.config.ttl.enabled | quote }}
- name: FF_UPGRADE_TRACE_TIER_ENABLED
  value: "true"
{{- if gt (int64 .Values.config.ttl.ttl_period_seconds.longlived) 3153600000 }}
{{- fail (printf "config.ttl.ttl_period_seconds.longlived: %v is above the 36500-day maximum (3153600000 seconds)" .Values.config.ttl.ttl_period_seconds.longlived) }}
{{- end }}
- name: TRACE_TIER_TTL_DURATION_SEC_MAP
  value: "{ \"longlived\": {{ .Values.config.ttl.ttl_period_seconds.longlived }}, \"shortlived\": {{ .Values.config.ttl.ttl_period_seconds.shortlived }} }"
{{- if .Values.config.ttl.longlivedAllowedDays }}
- name: LONGLIVED_TTL_ALLOWED_DAYS
  value: {{ include "langsmith.longlivedAllowedDays" . | quote }}
{{- end }}
{{- if (.Values.config.ttl.perProjectRetention | default dict).enabled }}
- name: FF_PER_PROJECT_RETENTION_ENABLED
  value: "true"
- name: PROJECT_TTL_SMITHDB_SYNC_ENABLED
  value: "true"
{{- end }}
{{- end }}
{{- if .Values.config.workspaceScopeOrgInvitesEnabled }}
- name: FF_WORKSPACE_SCOPE_ORG_INVITES_ENABLED
  value: {{ .Values.config.workspaceScopeOrgInvitesEnabled | quote }}
{{- end }}
{{- if .Values.config.infoEndpointAuthRequired }}
- name: FF_INFO_ENDPOINT_AUTH_REQUIRED
  value: {{ .Values.config.infoEndpointAuthRequired | quote }}
{{- end }}
{{- /* Blob storage is required and always on as of v0.18. */}}
- name: FF_S3_STORAGE_ENABLED
  value: "true"
- name: FF_BLOB_STORAGE_ENABLED
  value: "true"
{{- $blobStorage := include "langsmith.blobStorage.config" . | fromYaml }}
- name: BLOB_STORAGE_ENGINE
  value: {{ $blobStorage.engine | quote }}
- name: MIN_BLOB_STORAGE_SIZE_KB
  value: {{ ternary 0 $blobStorage.minBlobStorageSizeKb .Values.clickhouse.external.hybrid | quote }}
{{- if (or (eq $blobStorage.engine "S3") (eq $blobStorage.engine "s3") (eq $blobStorage.engine "GCS") (eq $blobStorage.engine "gcs")) }}
- name: S3_BUCKET_NAME
  value: {{ $blobStorage.bucketName | quote }}
- name: S3_RUN_MANIFEST_BUCKET_NAME
  value: {{ $blobStorage.bucketName | quote }}
- name: S3_API_URL
  value: {{ $blobStorage.apiURL | quote }}
- name: S3_ACCESS_KEY
  valueFrom:
    secretKeyRef:
      {{- include "langsmith.blobStorage.secretKeyRef" (dict "root" . "key" "accessKey") | nindent 6 }}
- name: S3_ACCESS_KEY_SECRET
  valueFrom:
    secretKeyRef:
      {{- include "langsmith.blobStorage.secretKeyRef" (dict "root" . "key" "secretKey") | nindent 6 }}
- name: S3_USE_PATH_STYLE
  value: {{ $blobStorage.s3UsePathStyle | quote }}
{{- if $blobStorage.kmsEncryptionEnabled }}
- name: S3_KMS_ENCRYPTION_ENABLED
  value: {{ $blobStorage.kmsEncryptionEnabled | quote }}
{{- if $blobStorage.kmsKeyArn }}
- name: S3_KMS_KEY_ARN
  value: {{ $blobStorage.kmsKeyArn | quote }}
{{- end }}
{{- end }}
{{- end }}
{{- if (or (eq $blobStorage.engine "Azure") (eq $blobStorage.engine "azure")) }}
- name: AZURE_STORAGE_ACCOUNT_NAME
  value: {{ $blobStorage.azureStorageAccountName | quote }}
- name: AZURE_STORAGE_CONTAINER_NAME
  value: {{ $blobStorage.azureStorageContainerName | quote }}
- name: AZURE_STORAGE_SERVICE_URL_OVERRIDE
  value: {{ $blobStorage.azureStorageServiceUrlOverride | quote }}
- name: AZURE_STORAGE_ACCOUNT_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: azure_storage_account_key
      optional: true
- name: AZURE_STORAGE_CONNECTION_STRING
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: azure_storage_connection_string
      optional: true
{{- end }}
- name: FF_CH_SEARCH_ENABLED
  value: {{ and .Values.clickhouse.enabled (not .Values.clickhouse.external.hybrid) .Values.config.blobStorage.chSearchEnabled | quote }}
{{ include "langsmith.conditionalEnvVarsResolved" . }}
- name: REDIS_RUNS_EXPIRY_SECONDS
  value: {{ .Values.config.settings.redisRunsExpirySeconds | quote }}
- name: LANGGRAPH_CLOUD_LICENSE_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: langsmith_license_key
      optional: {{ .Values.config.disableSecretCreation }}
{{- if .Values.config.deployment.enabled }}
{{- /* The single queue worker only reads SINGLE_WORKER_QUEUE ("default"), so a unified listener needs host jobs enqueued there. */}}
- name: HOST_QUEUE
  value: {{ ternary "default" "host" (eq (include "langsmith.listenerEmbedded" .) "true") | quote }}
- name: HOST_WORKER_RECONCILIATION_CRON_ENABLED
  value: "true"
- name: HOSTED_K8S_ROOT_DOMAIN
  value: {{ include "langsmith.hostnameWithoutProtocol" . | quote }}
- name: HOSTED_K8S_SHARED_INGRESS
  value: "true"
{{- end }}
- name: ENABLE_LGP_DEPLOYMENT_HEALTH_CHECK
  value: {{ .Values.config.deployment.ingressHealthCheckEnabled | quote }}
- name: ENABLE_UNCAPPED_LGP_DEPLOYMENT_RESOURCES
  value: {{ .Values.config.deployment.uncappedResourcesEnabled | quote }}
- name: ENABLE_LGP_SCALING_OVERRIDES
  value: {{ .Values.config.deployment.scalingOverridesEnabled | quote }}
{{- if and .Values.config.customCa.secretName .Values.config.customCa.secretKey }}
- name: SSL_CERT_FILE
  value: /etc/ssl/certs/custom-ca-certificates.crt
{{- end }}
{{- if .Values.ingestQueue.enabled }}
- name: GO_QUEUE_ENABLED_ALL
  value: "true"
- name: GO_FEEDBACK_QUEUE_ENABLED_ALL
  value: "true"
- name: FF_PERSIST_BATCHED_RUNS_SUCCESS_LOGGING
  value: "true"
{{- end }}
{{- if or .Values.config.agentBuilder.enabled .Values.fleet.enabled }}
- name: AGENT_BUILDER_ENCRYPTION_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: agent_builder_encryption_key
{{- end }}
{{- if .Values.insights.enabled }}
- name: CLIO_ENCRYPTION_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: insights_encryption_key
      optional: false
- name: CLIO_ENCRYPTION_KEY_PREVIOUS
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: insights_encryption_key_previous
      optional: true
{{- end }}
{{- if .Values.polly.enabled }}
- name: POLLY_ENCRYPTION_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: polly_encryption_key
      optional: false
{{- end }}
{{- if .Values.sandboxes.enabled }}
- name: SANDBOX_FEATURE_ENABLED
  value: "true"
- name: SANDBOX_RUNTIME_V2
  value: "always"
- name: SANDBOX_X_SERVICE_AUTH_JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: {{ include "langsmith.sandboxes.serviceAuthSecretKey" . }}
      {{- /* helm upgrade runs the pre-upgrade hook Jobs (backfill check, Postgres and
      ClickHouse migrations), which render this env, before it updates the
      chart-managed Secret. That Secret gains this key in this release, or when
      sandboxes are turned on, so the hooks must not wait for it. */}}
      optional: {{ or .Values.config.disableSecretCreation (not .Values.config.existingSecretName) }}
{{- end }}
{{- end }}

{{/*
Per-replica sizes for the selected SmithDB tier. Unknown components use the query sizes.
Args: root, component.
*/}}
{{- define "langsmith.smithdb.tierResources" -}}
{{- $root := .root -}}
{{- $tiers := dict
  "small" (dict
    "unified" (dict "cpu" "4" "memory" "16Gi" "cache" "100Gi")
    "query" (dict "cpu" "4" "memory" "8Gi" "cache" "200Gi")
    "ingestion" (dict "cpu" "4" "memory" "8Gi" "cache" "100Gi")
    "compaction" (dict "cpu" "2" "memory" "4Gi")
    "compactionWorker" (dict "cpu" "8" "memory" "16Gi" "cache" "100Gi")
    "clusterManager" (dict "cpu" "250m" "memory" "256Mi"))
  "medium" (dict
    "unified" (dict "cpu" "16" "memory" "64Gi" "cache" "300Gi")
    "query" (dict "cpu" "28" "memory" "48Gi" "cache" "200Gi")
    "ingestion" (dict "cpu" "16" "memory" "32Gi" "cache" "100Gi")
    "compaction" (dict "cpu" "4" "memory" "8Gi")
    "compactionWorker" (dict "cpu" "16" "memory" "32Gi" "cache" "100Gi")
    "clusterManager" (dict "cpu" "250m" "memory" "256Mi"))
  "large" (dict
    "unified" (dict "cpu" "32" "memory" "128Gi" "cache" "1000Gi")
    "query" (dict "cpu" "28" "memory" "50Gi" "cache" "1000Gi")
    "ingestion" (dict "cpu" "56" "memory" "150Gi" "cache" "1000Gi")
    "compaction" (dict "cpu" "8" "memory" "16Gi")
    "compactionWorker" (dict "cpu" "28" "memory" "50Gi" "cache" "300Gi")
    "clusterManager" (dict "cpu" "2" "memory" "2Gi")) -}}
{{- $tier := index $tiers $root.Values.smithdb.resourceTier -}}
{{- $resources := index $tier .component -}}
{{- if not $resources -}}
{{- $resources = index $tier "query" -}}
{{- end -}}
{{- toYaml $resources -}}
{{- end }}

{{/*
Resolve a SmithDB component's resources. An explicit component resources block replaces the tier.
Args: root, component.
*/}}
{{- define "langsmith.smithdb.resources" -}}
{{- $deployment := (index .root.Values.smithdb .component).deployment -}}
{{- $componentResources := get $deployment "resources" -}}
{{- if $componentResources -}}
{{- toYaml $componentResources -}}
{{- else -}}
{{- $resources := omit (include "langsmith.smithdb.tierResources" . | fromYaml) "cache" -}}
{{- toYaml (dict "requests" $resources "limits" $resources) -}}
{{- end -}}
{{- end }}

{{/*
Tier cache volume size for a SmithDB component. Empty for components without a cache.
Args: root, component.
*/}}
{{- define "langsmith.smithdb.cacheSize" -}}
{{- get (include "langsmith.smithdb.tierResources" . | fromYaml) "cache" -}}
{{- end }}

{{/*
Query cache limit from the resolved cache volume. Both generated and custom inline
PVCs carry their size in the claim template; emptyDir uses the container limit.
Args: component, volumes, resources.
*/}}
{{- define "langsmith.smithdb.queryCacheLimit" -}}
{{- range .volumes -}}
{{- if eq .name "cache" -}}
{{- if hasKey . "ephemeral" -}}
value: {{ required (printf "smithdb.%s cache volume requires requests.storage." $.component) (dig "ephemeral" "volumeClaimTemplate" "spec" "resources" "requests" "storage" "" .) | quote }}
{{- else if hasKey . "emptyDir" -}}
{{- $_ := required (printf "smithdb.%s.deployment.resources.limits.ephemeral-storage is required for an emptyDir cache." $.component) (index (default (dict) $.resources.limits) "ephemeral-storage") -}}
valueFrom:
  resourceFieldRef:
    resource: limits.ephemeral-storage
    divisor: "0"
{{- end -}}
{{- end -}}
{{- end -}}
{{- end }}

{{/*
Default per-pod ephemeral cache volume for a disk-using SmithDB component, sized from cacheSize or the tier.
Args: root, component, optional cacheSize.
*/}}
{{- define "langsmith.smithdb.defaultCacheVolume" -}}
name: cache
ephemeral:
  volumeClaimTemplate:
    spec:
      accessModes: ["ReadWriteOnce"]
      {{- with .root.Values.smithdb.cache.storageClassName }}
      storageClassName: {{ . }}
      {{- end }}
      resources:
        requests:
          storage: {{ .cacheSize | default (include "langsmith.smithdb.cacheSize" .) }}
{{- end }}

{{/*
Resolve volumes for a disk-using SmithDB component. The user's deployment.volumes list is used
as given. When the container still mounts a volume named cache and the list does not define one,
the default cache volume is prepended, so extra volumes can be added without restating the cache.
Args: root, component, optional config, optional cacheSize.
*/}}
{{- define "langsmith.smithdb.volumes" -}}
{{- $deployment := .config | default (index .root.Values.smithdb .component).deployment -}}
{{- $mountsCache := false -}}
{{- range $deployment.volumeMounts -}}
{{- if and (eq .mountPath "/data") (ne .name "cache") -}}
{{- fail (printf "smithdb.%s cache volume mounted at /data must be named cache." $.component) -}}
{{- end -}}
{{- if eq .name "cache" -}}
{{- $mountsCache = true -}}
{{- end -}}
{{- end -}}
{{- $volumes := default (list) $deployment.volumes -}}
{{- $hasCache := false -}}
{{- range $volumes -}}
{{- if eq .name "cache" -}}
{{- $hasCache = true -}}
{{- if not (or (hasKey . "emptyDir") (hasKey . "ephemeral")) -}}
{{- fail (printf "smithdb.%s cache volume must use emptyDir or ephemeral.volumeClaimTemplate; existing PVC references are not supported." $.component) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- if and $mountsCache (not $hasCache) -}}
{{- $volumes = prepend $volumes (include "langsmith.smithdb.defaultCacheVolume" . | fromYaml) -}}
{{- end -}}
{{- toYaml $volumes -}}
{{- end }}

{{/* Compute NUM_WORKERS from a CPU limit (cores or millicores). */}}
{{- define "langsmith.smithdb.migrationNumWorkers" -}}
{{- $cpu := toString . -}}
{{- $cores := float64 $cpu -}}
{{- if hasSuffix "m" $cpu -}}
{{- $cores = mulf (float64 (trimSuffix "m" $cpu)) 0.001 -}}
{{- end -}}
{{- max 1 (int (floor (mulf $cores 0.75))) -}}
{{- end }}

{{/*
SmithDB resource name prefix.
*/}}
{{- define "langsmith.smithdb.fullname" -}}
{{- printf "%s-%s" (include "langsmith.fullname" .) .Values.smithdb.name | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Name of the secret containing credentials for the SmithDB migration taskdb Postgres.
*/}}
{{- define "langsmith.smithdb.taskdbPostgresSecretName" -}}
{{- $taskdb := .Values.smithdb.migration.taskdb.postgres -}}
{{- if and $taskdb.external.enabled $taskdb.external.existingSecretName }}
{{- $taskdb.external.existingSecretName }}
{{- else if and (not $taskdb.external.enabled) $taskdb.auth.existingSecretName }}
{{- $taskdb.auth.existingSecretName }}
{{- else }}
{{- printf "%s-%s" (include "langsmith.smithdb.fullname" .) $taskdb.name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}

{{/*
Name of the service account for the SmithDB migration taskdb Postgres.
*/}}
{{- define "langsmith.smithdb.taskdbPostgresServiceAccountName" -}}
{{- $taskdb := .Values.smithdb.migration.taskdb.postgres -}}
{{- if $taskdb.serviceAccount.create -}}
{{- default (printf "%s-%s" (include "langsmith.smithdb.fullname" .) $taskdb.name) $taskdb.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
{{- default "default" $taskdb.serviceAccount.name }}
{{- end -}}
{{- end }}

{{/*
Name of a SmithDB component Service or Deployment: the SmithDB fullname, suffixed with the
component's `name` when it sets one.
Args: root, component.
*/}}
{{- define "langsmith.smithdb.componentName" -}}
{{- $root := .root -}}
{{- $component := .component -}}
{{- $componentValues := index $root.Values.smithdb $component -}}
{{- printf "%s%s" (include "langsmith.smithdb.fullname" $root) (ternary (printf "-%s" $componentValues.name) "" (hasKey $componentValues "name")) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Non-empty when SmithDB runs as separate per-role workloads (smithdb.topology cluster).
*/}}
{{- define "langsmith.smithdb.clusterTopology" -}}
{{- if and .Values.smithdb.enabled (eq .Values.smithdb.topology "cluster") -}}true{{- end -}}
{{- end }}

{{/*
Non-empty when SmithDB runs as one `smithdb all` workload (smithdb.topology unified).
*/}}
{{- define "langsmith.smithdb.unifiedTopology" -}}
{{- if and .Values.smithdb.enabled (eq .Values.smithdb.topology "unified") -}}true{{- end -}}
{{- end }}

{{/*
Non-empty when the SmithDB migration Job and its taskdb render. A BYOC
destination migration reads ClickHouse and writes to the data plane, so it
runs without a local SmithDB.
*/}}
{{- define "langsmith.smithdb.migrationEnabled" -}}
{{- if and .Values.smithdb.langsmith.migration.enabled (or .Values.smithdb.enabled .Values.smithdb.migration.byocDestination.enabled) -}}true{{- end -}}
{{- end }}

{{/*
JSON list of the smithdb.* keys of the rendered SmithDB service workloads.
*/}}
{{- define "langsmith.smithdb.metricsComponents" -}}
{{- $components := list -}}
{{- if include "langsmith.smithdb.unifiedTopology" . -}}
{{- $components = list "unified" -}}
{{- else if include "langsmith.smithdb.clusterTopology" . -}}
{{- range $component := list "query" "mutations" "runRules" "statsQuery" "exportQuery" "ingestion" "compaction" "compactionWorker" "clusterManager" -}}
{{- if dig "enabled" true (index $.Values.smithdb $component) -}}
{{- $components = append $components $component -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- toJson $components -}}
{{- end }}

{{/*
Name of the headless Service that publishes one DNS record per pod of a SmithDB component.
Args: root, component.
*/}}
{{- define "langsmith.smithdb.metricsServiceName" -}}
{{- printf "%s-metrics" (include "langsmith.smithdb.componentName" . | trunc 55 | trimSuffix "-") -}}
{{- end }}

{{/*
JSON map of SmithDB component name to its headless metrics Service URL, which the
queue scrapes for self-hosted telemetry.
*/}}
{{- define "langsmith.smithdb.metricsEndpoints" -}}
{{- $endpoints := dict -}}
{{- range $component := include "langsmith.smithdb.metricsComponents" . | fromJsonArray -}}
{{- $componentValues := index $.Values.smithdb $component -}}
{{- $serviceName := include "langsmith.smithdb.metricsServiceName" (dict "root" $ "component" $component) -}}
{{- $url := printf "http://%s.%s.svc.%s:%v" $serviceName ($.Values.namespace | default $.Release.Namespace) $.Values.clusterDomain $componentValues.containerPort -}}
{{- $_ := set $endpoints ($componentValues.name | default $component) $url -}}
{{- end -}}
{{- toJson $endpoints -}}
{{- end }}

{{/*
Name of the shared SmithDB service account.
Args: root.
*/}}
{{- define "langsmith.smithdb.serviceAccountName" -}}
{{- $root := .root -}}
{{- if $root.Values.smithdb.serviceAccount.create -}}
{{- default (include "langsmith.smithdb.fullname" $root) $root.Values.smithdb.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
{{- default "default" $root.Values.smithdb.serviceAccount.name }}
{{- end -}}
{{- end }}

{{/*
Common init containers shared by every SmithDB workload.
*/}}
{{- define "langsmith.smithdb.commonInitContainers" -}}
{{- toYaml .Values.smithdb.commonInitContainers -}}
{{- end }}

{{/*
SmithDB internal service URL used by LangSmith and SmithDB gRPC clients.
Args: root, component, port.
*/}}
{{- define "langsmith.smithdb.grpcServiceUrl" -}}
{{- $root := .root -}}
{{- $component := .component -}}
{{- $port := .port -}}
{{- printf "%s.%s.svc.%s:%v" (include "langsmith.smithdb.componentName" (dict "root" $root "component" $component)) ($root.Values.namespace | default $root.Release.Namespace) $root.Values.clusterDomain $port }}
{{- end }}

{{/*
SmithDB HTTP-style endpoint used by SmithDB workloads for internal component calls.
Args: root, component, port.
*/}}
{{- define "langsmith.smithdb.httpServiceUrl" -}}
{{- printf "http://%s" (include "langsmith.smithdb.grpcServiceUrl" .) }}
{{- end }}

{{/*
SmithDB cluster-manager HTTP endpoint used by SmithDB services.
*/}}
{{- define "langsmith.smithdb.clusterManagerHttpEndpoint" -}}
{{- include "langsmith.smithdb.httpServiceUrl" (dict "root" . "component" "clusterManager" "port" .Values.smithdb.clusterManager.service.port) }}
{{- end }}

{{/*
SmithDB cluster-manager client env vars. Args: root, service.
*/}}
{{- define "langsmith.smithdb.clusterManagerClientEnv" -}}
{{- $root := .root -}}
{{- $service := upper .service -}}
{{- $prefix := printf "SMITHDB_%s__CLUSTER_MANAGER" $service -}}
- name: {{ $prefix }}__ENABLED
  value: "true"
- name: {{ $prefix }}__ENDPOINT
  value: {{ include "langsmith.smithdb.clusterManagerHttpEndpoint" $root | quote }}
- name: {{ $prefix }}__STATUS_INTERVAL
  value: "1s"
- name: {{ $prefix }}__RETRY_DELAY
  value: "1s"
- name: {{ $prefix }}__STATUS_BUFFER_SIZE
  value: "32"
- name: {{ $prefix }}__CONNECT_TIMEOUT
  value: "1s"
{{- end }}

{{/*
SmithDB component env vars.
Args: root, service, displayName.
*/}}
{{- define "langsmith.smithdb.componentEnv" -}}
{{- $root := .root -}}
{{- $service := .service -}}
{{- $envVars := include "langsmith.smithdb.serviceEnv" (dict "root" $root "service" $service "displayName" .displayName) | fromYamlArray -}}
{{- if $root.Values.smithdb.enabled }}
{{- $envVars = concat $envVars (include "langsmith.smithdb.clusterManagerClientEnv" (dict "root" $root "service" $service) | fromYamlArray) -}}
{{- end }}
{{- if eq $service "QUERY" }}
{{- $envVars = concat $envVars (include "langsmith.smithdb.queryEnv" $root | fromYamlArray) -}}
{{- end }}
{{- toYaml $envVars }}
{{- end }}

{{/*
Env the chart sets on every SmithDB query process, including the unified pod.
Override in smithdb.commonEnv or a component's deployment.extraEnv.
*/}}
{{- define "langsmith.smithdb.queryEnv" -}}
- name: SMITHDB_QUERY__MEMORY_ATTRIBUTION_ENABLED
  value: "false"
{{- end }}

{{/*
Env the chart sets on the separate run-rules query service. Run-rule scans cover a rule's whole
window, so they get longer request and query timeouts than interactive queries.
Override in smithdb.commonEnv or smithdb.runRules.deployment.extraEnv.
*/}}
{{- define "langsmith.smithdb.runRulesEnv" -}}
- name: SMITHDB_QUERY__REQUEST_TIMEOUT
  value: "2m"
- name: SMITHDB_QUERY__EXECUTION_CONFIG__QUERY_TIMEOUT
  value: "2m"
{{- end }}

{{/*
SH_TO_BYOC_S3_* entries from commonEnv and smithdb.commonEnv, keyed by name. The BYOC inventory jobs
read the same entries, so customers set the destination once.
*/}}
{{- define "langsmith.smithdb.migration.byocSourceEnv" -}}
{{- $sources := dict -}}
{{- range concat .Values.commonEnv .Values.smithdb.commonEnv -}}
{{- if hasPrefix "SH_TO_BYOC_S3_" .name -}}
{{- $_ := set $sources .name . -}}
{{- end -}}
{{- end -}}
{{- toYaml $sources -}}
{{- end }}

{{/*
Copies SH_TO_BYOC_S3_* entries, including valueFrom, to SmithDB env names. Unset sources are skipped.
Args: root, prefix, fields (dict of source suffix to SmithDB field).
*/}}
{{- define "langsmith.smithdb.migration.byocMappedEnv" -}}
{{- $sources := include "langsmith.smithdb.migration.byocSourceEnv" .root | fromYaml -}}
{{- $envVars := list -}}
{{- range $source, $field := .fields -}}
{{- with get $sources (printf "SH_TO_BYOC_S3_%s" $source) -}}
{{- $envVars = append $envVars (set (omit . "name") "name" (printf "%s__%s" $.prefix $field)) -}}
{{- end -}}
{{- end -}}
{{- toYaml $envVars -}}
{{- end }}

{{/*
Env for the SmithDB migration's BYOC destination store: S3 on aws, GCS on gcp. GCS uses the pod's Google
identity, so only the bucket carries over.
Args: root, prefix (for example SMITHDB_MIGRATION__OUTPUT__OBJECT_STORE).
*/}}
{{- define "langsmith.smithdb.migration.byocObjectStoreEnv" -}}
{{- $store := ternary "gcs" "s3" (eq .root.Values.smithdb.migration.byocDestination.cloud "gcp") -}}
{{- $fields := dict "BUCKET" "S3__BUCKET" "REGION" "S3__REGION" "ENDPOINT" "S3__ENDPOINT" "ROLE_ARN" "S3__ROLE_ARN" -}}
{{- if eq $store "gcs" -}}
{{- $fields = dict "BUCKET" "GCS__BUCKET" -}}
{{- end -}}
{{- $envVars := list
  (dict "name" (printf "%s__TYPE" .prefix) "value" $store)
  (dict "name" (printf "%s__%s__ROOT_FOLDER" .prefix (upper $store)) "value" "smithdb")
-}}
{{- $mapped := include "langsmith.smithdb.migration.byocMappedEnv" (dict "root" .root "prefix" .prefix "fields" $fields) | fromYamlArray -}}
{{- toYaml (concat $envVars $mapped) -}}
{{- end }}

{{/*
SmithDB migration component env with the read-side object store and metastore pointed at the BYOC
destination. Only the migration Job uses it, so other SmithDB workloads keep this install's stores.
*/}}
{{- define "langsmith.smithdb.migration.byocComponentEnv" -}}
{{- $root := . -}}
{{- $metastore := $root.Values.smithdb.migration.byocDestination.metastore -}}
{{- $prefix := "SMITHDB_MIGRATION" -}}
{{- $envVars := list -}}
{{- range include "langsmith.smithdb.componentEnv" (dict "root" $root "service" "MIGRATION" "displayName" "smithdb-migration") | fromYamlArray -}}
{{- if not (or (hasPrefix (printf "%s__OBJECT_STORE__" $prefix) .name) (hasPrefix (printf "%s__METASTORE__" $prefix) .name)) -}}
{{- $envVars = append $envVars . -}}
{{- end -}}
{{- end -}}
{{- $objectStoreEnv := include "langsmith.smithdb.migration.byocObjectStoreEnv" (dict "root" $root "prefix" (printf "%s__OBJECT_STORE" $prefix)) | fromYamlArray -}}
{{- if eq $root.Values.smithdb.migration.byocDestination.cloud "gcp" -}}
{{- /* The proxy logs in with the pod's IAM token and encrypts the hop to Cloud SQL, so SmithDB sends no password over the loopback. */ -}}
{{- $metastoreEnv := list
  (dict "name" (printf "%s__METASTORE__TYPE" $prefix) "value" "postgres")
  (dict "name" (printf "%s__METASTORE__DEFAULT_URI" $prefix) "value" "gs://")
  (dict "name" (printf "%s__METASTORE__HOST" $prefix) "value" "127.0.0.1")
  (dict "name" (printf "%s__METASTORE__PORT" $prefix) "value" (include "langsmith.smithdb.migration.cloudSqlProxyPort" .))
  (dict "name" (printf "%s__METASTORE__DATABASE" $prefix) "value" (toString $metastore.database))
  (dict "name" (printf "%s__METASTORE__USERNAME" $prefix) "value" (toString $metastore.username))
  (dict "name" (printf "%s__METASTORE__USE_SSL" $prefix) "value" "false")
-}}
{{- toYaml (concat $envVars $objectStoreEnv $metastoreEnv) }}
{{- else -}}
{{- $metastoreEnv := list
  (dict "name" (printf "%s__METASTORE__TYPE" $prefix) "value" "postgres")
  (dict "name" (printf "%s__METASTORE__DEFAULT_URI" $prefix) "value" "s3://")
  (dict "name" (printf "%s__METASTORE__HOST" $prefix) "value" (toString $metastore.host))
  (dict "name" (printf "%s__METASTORE__PORT" $prefix) "value" (toString $metastore.port))
  (dict "name" (printf "%s__METASTORE__DATABASE" $prefix) "value" (toString $metastore.database))
  (dict "name" (printf "%s__METASTORE__USERNAME" $prefix) "value" (toString $metastore.username))
  (dict "name" (printf "%s__METASTORE__IAM_AUTH_PROVIDER" $prefix) "value" "aws")
  (dict "name" (printf "%s__METASTORE__USE_SSL" $prefix) "value" "true")
-}}
{{- $overrideFields := dict "REGION" "REGION" "ROLE_ARN" "ROLE_ARN" -}}
{{- $overrideEnv := include "langsmith.smithdb.migration.byocMappedEnv" (dict "root" $root "prefix" (printf "%s__METASTORE__AWS_CREDENTIAL_OVERRIDES" $prefix) "fields" $overrideFields) | fromYamlArray -}}
{{- toYaml (concat $envVars $objectStoreEnv $metastoreEnv $overrideEnv) }}
{{- end -}}
{{- end }}

{{/*
Loopback port of the BYOC migration's Cloud SQL Auth Proxy. It and the proxy's health port avoid 5432 and 9801,
which a SmithDB init container that proxies this installation's own Cloud SQL may already hold.
*/}}
{{- define "langsmith.smithdb.migration.cloudSqlProxyPort" -}}15432{{- end }}

{{/*
Cloud SQL Auth Proxy for a gcp BYOC destination, as a native sidecar: it starts before the migration and
stops after it, so the Job completes. It reaches the metastore over Private Service Connect and logs in
as the pod's Google service account (--auto-iam-authn).
*/}}
{{- define "langsmith.smithdb.migration.cloudSqlProxy" -}}
{{- $healthPort := 19801 -}}
name: byoc-cloud-sql-proxy
image: {{ include "langsmith.image" (dict "Values" .Values "Chart" .Chart "component" "cloudSqlProxyImage") | quote }}
imagePullPolicy: {{ .Values.images.cloudSqlProxyImage.pullPolicy }}
restartPolicy: Always
args:
  - "--psc"
  - "--auto-iam-authn"
  - "--address=127.0.0.1"
  - "--port={{ include "langsmith.smithdb.migration.cloudSqlProxyPort" . }}"
  - "--health-check"
  - "--http-address=0.0.0.0"
  - "--http-port={{ $healthPort }}"
  - "--exit-zero-on-sigterm"
  - "--structured-logs"
  - {{ .Values.smithdb.migration.byocDestination.metastore.instanceConnectionName | quote }}
startupProbe:
  httpGet:
    path: /startup
    port: {{ $healthPort }}
  periodSeconds: 1
  failureThreshold: 60
livenessProbe:
  httpGet:
    path: /liveness
    port: {{ $healthPort }}
  periodSeconds: 10
  failureThreshold: 3
securityContext:
  runAsNonRoot: true
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: ["ALL"]
resources:
  requests:
    cpu: 50m
    memory: 64Mi
  limits:
    memory: 256Mi
{{- end }}

{{/*
SmithDB OTEL resource attributes.
*/}}
{{- define "langsmith.smithdb.otelResourceAttributes" -}}
{{- $resourceAttributes := list "pod_name=$(POD_NAME)" "k8s.pod.name=$(POD_NAME)" "container_name=$(CONTAINER_NAME)" "k8s.container.name=$(CONTAINER_NAME)" -}}
{{- join "," $resourceAttributes -}}
{{- end }}

{{/*
SmithDB OTLP endpoint. The chart models TLS separately, while the standard
OTEL_EXPORTER_OTLP_ENDPOINT consumed by SmithDB requires a URI scheme.
*/}}
{{- define "langsmith.smithdb.otelEndpoint" -}}
{{- $tracing := .Values.config.observability.tracing -}}
{{- printf "%s://%s" (ternary "https" "http" $tracing.useTls) $tracing.endpoint -}}
{{- end }}

{{/*
SmithDB Beacon log export environment.
*/}}
{{- define "langsmith.smithdb.beaconEnv" -}}
- name: BEACON_LOGGING_ENABLED
  value: {{ .Values.config.telemetry.logs | quote }}
- name: BEACON_TRACING_ENABLED
  value: {{ .Values.config.telemetry.traces | quote }}
- name: PHONE_HOME_ENABLED
  value: {{ or .Values.config.telemetry.logs .Values.config.telemetry.traces | quote }}
- name: LANGSMITH_LICENSE_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: langsmith_license_key
      optional: {{ .Values.config.disableSecretCreation }}
{{- end }}

{{/*
Common per-process SmithDB env: metrics profile, logging, OpenTelemetry, pod identity, allocator.
With config.customCa, SmithDB trusts that bundle and the image's own CA certificates.
Args: root, service, displayName, optional prefix (defaults to SMITHDB_<service>).
*/}}
{{- define "langsmith.smithdb.baseEnv" -}}
{{- $root := .root -}}
{{- $prefix := .prefix | default (printf "SMITHDB_%s" (upper .service)) -}}
{{- $displayName := .displayName -}}
{{- $tracing := $root.Values.config.observability.tracing -}}
{{- $tracingEnabled := and $tracing.enabled (eq $tracing.exporter "grpc") -}}
{{- /* Override with <prefix>__METRICS__MODE=all in commonEnv or extraEnv. */}}
- name: {{ $prefix }}__METRICS__MODE
  value: "critical"
- name: {{ $prefix }}__LOGGING__FORMAT
  value: {{ ternary "opentelemetry" "json" $tracingEnabled | quote }}
- name: {{ $prefix }}__LOGGING__TRACING_ENABLED
  value: {{ $tracingEnabled | quote }}
- name: {{ $prefix }}__LOGGING__SERVICE_NAME
  value: {{ $displayName | quote }}
- name: NODE_IP
  valueFrom:
    fieldRef:
      fieldPath: status.hostIP
- name: NODE_NAME
  valueFrom:
    fieldRef:
      fieldPath: spec.nodeName
- name: POD_NAME
  valueFrom:
    fieldRef:
      fieldPath: metadata.name
- name: POD_UID
  valueFrom:
    fieldRef:
      fieldPath: metadata.uid
- name: POD_IP
  valueFrom:
    fieldRef:
      fieldPath: status.podIP
- name: CONTAINER_NAME
  value: {{ $displayName | quote }}
{{- if $tracingEnabled }}
- name: OTEL_EXPORTER_OTLP_ENDPOINT
  value: {{ include "langsmith.smithdb.otelEndpoint" $root | quote }}
{{- /* SmithDB exports OTLP over gRPC. */}}
- name: OTEL_EXPORTER_OTLP_PROTOCOL
  value: "grpc"
{{- end }}
- name: OTEL_SERVICE_NAME
  value: {{ $displayName | quote }}
- name: OTEL_RESOURCE_ATTRIBUTES
  value: {{ include "langsmith.smithdb.otelResourceAttributes" $root | quote }}
{{ include "langsmith.smithdb.beaconEnv" $root }}
- name: _RJEM_MALLOC_CONF
  value: "prof:true,prof_active:false,lg_prof_sample:19"
{{- if and $root.Values.config.customCa.secretName $root.Values.config.customCa.secretKey }}
- name: SSL_CERT_FILE
  value: /etc/ssl/certs/custom-ca-certificates.crt
- name: SSL_CERT_DIR
  value: /etc/ssl/certs
{{- end }}
{{- end }}

{{/*
Shared SmithDB service env vars (object store + metastore + base env).
Args: root, service, displayName, optional prefix (defaults to SMITHDB_<service>).
*/}}
{{- define "langsmith.smithdb.serviceEnv" -}}
{{- $root := .root -}}
{{- $service := .service -}}
{{- $displayName := .displayName -}}
{{- $prefix := .prefix | default (printf "SMITHDB_%s" (upper $service)) -}}
{{- $objectStoreType := lower (default "s3" $root.Values.smithdb.config.objectStore.type) -}}
{{- $objectStoreRootFolder := "smithdb" -}}
- name: {{ $prefix }}__OBJECT_STORE__TYPE
  value: {{ $objectStoreType | quote }}
{{- if eq $objectStoreType "s3" }}
- name: {{ $prefix }}__OBJECT_STORE__S3__BUCKET
  value: {{ $root.Values.smithdb.config.objectStore.bucket | quote }}
- name: {{ $prefix }}__OBJECT_STORE__S3__ROOT_FOLDER
  value: {{ $objectStoreRootFolder | quote }}
{{- with $root.Values.smithdb.config.objectStore.s3.region }}
- name: {{ $prefix }}__OBJECT_STORE__S3__REGION
  value: {{ . | quote }}
{{- end }}
{{- with $root.Values.smithdb.config.objectStore.s3.endpoint }}
- name: {{ $prefix }}__OBJECT_STORE__S3__ENDPOINT
  value: {{ . | quote }}
{{- end }}
{{- if hasKey $root.Values.smithdb.config.objectStore.s3 "allowHttp" }}
- name: {{ $prefix }}__OBJECT_STORE__S3__ALLOW_HTTP
  value: {{ $root.Values.smithdb.config.objectStore.s3.allowHttp | quote }}
{{- end }}
{{- if $root.Values.smithdb.config.objectStore.s3.accessKeyIdSecretKey }}
- name: {{ $prefix }}__OBJECT_STORE__S3__ACCESS_KEY_ID
  valueFrom:
    secretKeyRef:
      name: {{ $root.Values.smithdb.config.existingSecretName }}
      key: {{ $root.Values.smithdb.config.objectStore.s3.accessKeyIdSecretKey }}
{{- end }}
{{- if $root.Values.smithdb.config.objectStore.s3.secretAccessKeySecretKey }}
- name: {{ $prefix }}__OBJECT_STORE__S3__SECRET_ACCESS_KEY
  valueFrom:
    secretKeyRef:
      name: {{ $root.Values.smithdb.config.existingSecretName }}
      key: {{ $root.Values.smithdb.config.objectStore.s3.secretAccessKeySecretKey }}
{{- end }}
{{- if $root.Values.smithdb.config.objectStore.s3.kmsEncryptionEnabled }}
- name: {{ $prefix }}__OBJECT_STORE__S3__KMS_ENCRYPTION_ENABLED
  value: {{ $root.Values.smithdb.config.objectStore.s3.kmsEncryptionEnabled | quote }}
{{- with $root.Values.smithdb.config.objectStore.s3.kmsKeyArn }}
- name: {{ $prefix }}__OBJECT_STORE__S3__KMS_KEY_ARN
  value: {{ . | quote }}
{{- end }}
{{- end }}
{{- else if eq $objectStoreType "gcs" }}
- name: {{ $prefix }}__OBJECT_STORE__GCS__BUCKET
  value: {{ $root.Values.smithdb.config.objectStore.bucket | quote }}
- name: {{ $prefix }}__OBJECT_STORE__GCS__ROOT_FOLDER
  value: {{ $objectStoreRootFolder | quote }}
{{- with $root.Values.smithdb.config.objectStore.gcs.endpoint }}
- name: GOOGLE_BASE_URL
  value: {{ trimSuffix "/" . | quote }}
{{- end }}
{{- else if eq $objectStoreType "azure" }}
- name: {{ $prefix }}__OBJECT_STORE__AZURE__CONTAINER
  value: {{ $root.Values.smithdb.config.objectStore.bucket | quote }}
- name: {{ $prefix }}__OBJECT_STORE__AZURE__ROOT_FOLDER
  value: {{ $objectStoreRootFolder | quote }}
- name: {{ $prefix }}__OBJECT_STORE__AZURE__ACCOUNT_NAME
  value: {{ $root.Values.smithdb.config.objectStore.azure.accountName | quote }}
{{- with $root.Values.smithdb.config.objectStore.azure.endpoint }}
- name: {{ $prefix }}__OBJECT_STORE__AZURE__ENDPOINT
  value: {{ . | quote }}
{{- end }}
{{- if hasKey $root.Values.smithdb.config.objectStore.azure "allowHttp" }}
- name: {{ $prefix }}__OBJECT_STORE__AZURE__ALLOW_HTTP
  value: {{ $root.Values.smithdb.config.objectStore.azure.allowHttp | quote }}
{{- end }}
{{- if $root.Values.smithdb.config.objectStore.azure.accessKeySecretKey }}
- name: {{ $prefix }}__OBJECT_STORE__AZURE__ACCESS_KEY
  valueFrom:
    secretKeyRef:
      name: {{ $root.Values.smithdb.config.existingSecretName }}
      key: {{ $root.Values.smithdb.config.objectStore.azure.accessKeySecretKey }}
{{- end }}
{{- end }}
- name: {{ $prefix }}__METASTORE__TYPE
  value: "postgres"
- name: {{ $prefix }}__METASTORE__DEFAULT_URI
  value: {{ get (dict "s3" "s3://" "gcs" "gs://" "azure" "az://") $objectStoreType | quote }}
- name: {{ $prefix }}__METASTORE__HOST
  valueFrom:
    secretKeyRef:
      name: {{ $root.Values.smithdb.config.existingSecretName }}
      key: {{ $root.Values.smithdb.config.metastore.hostSecretKey }}
- name: {{ $prefix }}__METASTORE__PORT
  value: {{ $root.Values.smithdb.config.metastore.port | quote }}
- name: {{ $prefix }}__METASTORE__DATABASE
  valueFrom:
    secretKeyRef:
      name: {{ $root.Values.smithdb.config.existingSecretName }}
      key: {{ $root.Values.smithdb.config.metastore.databaseSecretKey }}
- name: {{ $prefix }}__METASTORE__USERNAME
{{- if $root.Values.smithdb.config.metastore.iamUsername }}
  value: {{ $root.Values.smithdb.config.metastore.iamUsername | quote }}
{{- else }}
  valueFrom:
    secretKeyRef:
      name: {{ $root.Values.smithdb.config.existingSecretName }}
      key: {{ $root.Values.smithdb.config.metastore.usernameSecretKey }}
{{- end }}
{{- if $root.Values.smithdb.config.metastore.passwordSecretKey }}
- name: {{ $prefix }}__METASTORE__PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ $root.Values.smithdb.config.existingSecretName }}
      key: {{ $root.Values.smithdb.config.metastore.passwordSecretKey }}
{{- end }}
{{- with $root.Values.smithdb.config.metastore.iamAuthProvider }}
- name: {{ $prefix }}__METASTORE__IAM_AUTH_PROVIDER
  value: {{ . | quote }}
{{- end }}
{{- if and (eq $root.Values.smithdb.config.metastore.iamAuthProvider "aws") $root.Values.smithdb.config.objectStore.s3.region }}
- name: AWS_REGION
  value: {{ $root.Values.smithdb.config.objectStore.s3.region | quote }}
- name: AWS_DEFAULT_REGION
  value: {{ $root.Values.smithdb.config.objectStore.s3.region | quote }}
{{- end }}
- name: {{ $prefix }}__METASTORE__USE_SSL
  value: {{ $root.Values.smithdb.config.metastore.useSsl | quote }}
{{ include "langsmith.smithdb.baseEnv" (dict "root" $root "service" $service "displayName" $displayName "prefix" $prefix) }}
{{- end }}


{{- define "aceBackend.serviceAccountName" -}}
{{- if .Values.aceBackend.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.aceBackend.name) .Values.aceBackend.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.aceBackend.serviceAccount.name }}
{{- end -}}
{{- end -}}


{{- define "backend.serviceAccountName" -}}
{{- if .Values.backend.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.backend.name) .Values.backend.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.backend.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "clickhouse.serviceAccountName" -}}
{{- if .Values.clickhouse.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.clickhouse.name) .Values.clickhouse.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.clickhouse.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "frontend.serviceAccountName" -}}
{{- if .Values.frontend.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.frontend.name) .Values.frontend.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.frontend.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "hostBackend.serviceAccountName" -}}
{{- if .Values.hostBackend.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.hostBackend.name) .Values.hostBackend.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.hostBackend.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/* "true" when the backend pods serve the host-backend API. */}}
{{- define "langsmith.hostBackendEmbedded" -}}
{{- if and (or .Values.config.deployment.enabled .Values.hostBackend.enabled) (eq .Values.hostBackend.topology "unified") -}}
true
{{- end -}}
{{- end -}}

{{- define "langsmith.hostBackendStandalone" -}}
{{- if and (or .Values.config.deployment.enabled .Values.hostBackend.enabled) (ne .Values.hostBackend.topology "unified") -}}
true
{{- end -}}
{{- end -}}

{{/* The ServiceAccount that gets host-backend's RBAC. */}}
{{- define "langsmith.hostApiServiceAccountName" -}}
{{- if include "langsmith.hostBackendEmbedded" . -}}
{{ include "backend.serviceAccountName" . }}
{{- else -}}
{{ include "hostBackend.serviceAccountName" . }}
{{- end -}}
{{- end -}}

{{- define "langsmith.hostBackendUrl" -}}
http://{{ include "langsmith.fullname" . }}-{{ .Values.hostBackend.name }}.{{ .Values.namespace | default .Release.Namespace }}.svc.{{ .Values.clusterDomain }}:{{ .Values.hostBackend.service.port }}{{ if include "langsmith.hostBackendEmbedded" . }}/host{{ end }}
{{- end -}}

{{- define "listener.serviceAccountName" -}}
{{- if .Values.listener.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.listener.name) .Values.listener.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.listener.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
"true" when the queue workers run the listener's host jobs and crons (unified
topology), so no listener Deployment renders. Only applies to deployments.
*/}}
{{- define "langsmith.listenerEmbedded" -}}
{{- if and .Values.config.deployment.enabled (eq .Values.listener.topology "unified") -}}
true
{{- end -}}
{{- end -}}

{{/*
"true" when a separate listener Deployment runs (cluster topology).
*/}}
{{- define "langsmith.listenerStandalone" -}}
{{- if and .Values.config.deployment.enabled (ne .Values.listener.topology "unified") -}}
true
{{- end -}}
{{- end -}}

{{/*
The ServiceAccount that runs host jobs: the queue's with a unified listener
topology, else the listener's. It gets the listener's deployment RBAC.
*/}}
{{- define "langsmith.hostWorkerServiceAccountName" -}}
{{- if include "langsmith.listenerEmbedded" . -}}
{{ include "queue.serviceAccountName" . }}
{{- else -}}
{{ include "listener.serviceAccountName" . }}
{{- end -}}
{{- end -}}

{{- define "operator.serviceAccountName" -}}
{{- if .Values.operator.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.operator.name) .Values.operator.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.operator.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "platformBackend.serviceAccountName" -}}
{{- if .Values.platformBackend.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.platformBackend.name) .Values.platformBackend.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.platformBackend.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "playground.serviceAccountName" -}}
{{- if .Values.playground.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.playground.name) .Values.playground.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.playground.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "postgres.serviceAccountName" -}}
{{- if .Values.postgres.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.postgres.name) .Values.postgres.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.postgres.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "queue.serviceAccountName" -}}
{{- if .Values.queue.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.queue.name) .Values.queue.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.queue.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "ingestQueue.serviceAccountName" -}}
{{- if .Values.ingestQueue.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.ingestQueue.name) .Values.ingestQueue.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.ingestQueue.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "redis.serviceAccountName" -}}
{{- if .Values.redis.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.redis.name) .Values.redis.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.redis.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "rustfs.serviceAccountName" -}}
{{- if .Values.rustfs.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.rustfs.name) .Values.rustfs.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.rustfs.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "fleetToolServer.serviceAccountName" -}}
{{- if .Values.fleetToolServer.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.fleetToolServer.name) .Values.fleetToolServer.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.fleetToolServer.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "fleetTriggerServer.serviceAccountName" -}}
{{- if .Values.fleetTriggerServer.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.fleetTriggerServer.name) .Values.fleetTriggerServer.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.fleetTriggerServer.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
"true" when platform-backend serves the gateway (unified topology).
*/}}
{{- define "langsmith.agentGatewayUnified" -}}
{{- if and .Values.agentGateway.enabled (eq .Values.agentGateway.topology "unified") -}}
true
{{- end -}}
{{- end -}}

{{- define "agentGatewayEnvVars" -}}
{{- if include "langsmith.agentGatewayUnified" . }}
- name: EMBEDDED_AGENT_GATEWAY_ENABLED
  value: "true"
{{- else }}
- name: PORT
  value: {{ .Values.agentGateway.containerPort | quote }}
{{- end }}
{{- if .Values.presidioAnalyzer.enabled }}
{{- $presidioAnalyzerBaseUrl := include "presidioAnalyzer.baseUrl" . }}
- name: PRESIDIO_ANALYZER_URL
  value: "{{ $presidioAnalyzerBaseUrl }}:{{ .Values.presidioAnalyzer.service.port }}"
{{- end }}
{{- end -}}

{{- define "agentGateway.endpoint" -}}
{{- if include "langsmith.agentGatewayUnified" . -}}
http://{{ include "langsmith.fullname" . }}-{{ .Values.platformBackend.name }}.{{ .Values.namespace | default .Release.Namespace }}.svc.{{ .Values.clusterDomain }}:{{ .Values.platformBackend.service.port }}/gateway/
{{- else -}}
http://{{ include "langsmith.fullname" . }}-{{ .Values.agentGateway.name }}.{{ .Values.namespace | default .Release.Namespace }}.svc.{{ .Values.clusterDomain }}:{{ .Values.agentGateway.service.port }}
{{- end -}}
{{- end -}}

{{- define "agentGateway.serviceAccountName" -}}
{{- if .Values.agentGateway.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.agentGateway.name) .Values.agentGateway.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.agentGateway.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "presidioAnalyzer.baseUrl" -}}
http://{{ include "langsmith.fullname" . }}-{{ .Values.presidioAnalyzer.name }}.{{ .Values.namespace | default .Release.Namespace }}.svc.{{ .Values.clusterDomain }}
{{- end -}}

{{- define "presidioAnalyzer.serviceAccountName" -}}
{{- if .Values.presidioAnalyzer.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.fullname" .) .Values.presidioAnalyzer.name) .Values.presidioAnalyzer.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.presidioAnalyzer.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "fleetApiServer.serviceAccountName" -}}
{{- if .Values.fleet.apiServer.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.agentFeatures.fullname" (dict "root" . "product" "fleet")) .Values.fleet.apiServer.name) .Values.fleet.apiServer.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.fleet.apiServer.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "fleetQueue.serviceAccountName" -}}
{{- if .Values.fleet.queue.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.agentFeatures.fullname" (dict "root" . "product" "fleet")) .Values.fleet.queue.name) .Values.fleet.queue.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.fleet.queue.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "insightsApiServer.serviceAccountName" -}}
{{- if .Values.engineInsightsAgent.apiServer.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.agentFeatures.fullname" (dict "root" . "product" "engineInsightsAgent")) .Values.engineInsightsAgent.apiServer.name) .Values.engineInsightsAgent.apiServer.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.engineInsightsAgent.apiServer.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "insightsQueue.serviceAccountName" -}}
{{- if .Values.engineInsightsAgent.queue.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.agentFeatures.fullname" (dict "root" . "product" "engineInsightsAgent")) .Values.engineInsightsAgent.queue.name) .Values.engineInsightsAgent.queue.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.engineInsightsAgent.queue.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "pollyApiServer.serviceAccountName" -}}
{{- if .Values.polly.apiServer.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.agentFeatures.fullname" (dict "root" . "product" "polly")) .Values.polly.apiServer.name) .Values.polly.apiServer.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.polly.apiServer.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "pollyQueue.serviceAccountName" -}}
{{- if .Values.polly.queue.serviceAccount.create -}}
    {{ default (printf "%s-%s" (include "langsmith.agentFeatures.fullname" (dict "root" . "product" "polly")) .Values.polly.queue.name) .Values.polly.queue.serviceAccount.name | trunc 63 | trimSuffix "-" }}
{{- else -}}
    {{ default "default" .Values.polly.queue.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
Fullname prefix for a given agent feature product.
Usage: include "langsmith.agentFeatures.fullname" (dict "root" . "product" "fleet")
Produces: <release>-<namePrefix>  e.g. "langsmith-fleet"
*/}}
{{- define "langsmith.agentFeatures.fullname" -}}
{{- $root := index . "root" }}
{{- $product := index . "product" }}
{{- $prefix := (index $root.Values $product).namePrefix }}
{{- printf "%s-%s" (include "langsmith.fullname" $root) $prefix | trunc 63 | trimSuffix "-" }}
{{- end -}}

{{/*
Component name for StatefulSet-backed agent feature resources.
Kept to 52 chars so Kubernetes can append a 10-char controller revision hash
as a label value without exceeding the 63-char label limit.
Usage: include "langsmith.agentFeatures.componentName" (dict "root" . "product" "fleet" "component" "postgres")
*/}}
{{- define "langsmith.agentFeatures.componentName" -}}
{{- $root := index . "root" -}}
{{- $product := index . "product" -}}
{{- $componentName := index . "component" -}}
{{- $feature := index $root.Values $product -}}
{{- $component := index $feature $componentName -}}
{{- $suffix := printf "%s-%s" $feature.namePrefix $component.name -}}
{{- $prefixMaxLen := int (sub 51 (len $suffix)) -}}
{{- $prefix := include "langsmith.fullname" $root | trunc $prefixMaxLen | trimSuffix "-" -}}
{{- printf "%s-%s" $prefix $suffix -}}
{{- end -}}

{{/*
Postgres secret name for a given product.
Usage: include "langsmith.agentFeatures.postgresSecretName" (dict "root" . "product" "fleet")
*/}}
{{- define "langsmith.agentFeatures.postgresSecretName" -}}
{{- $root := index . "root" }}
{{- $product := index . "product" }}
{{- $pg := (index $root.Values $product).postgres }}
{{- if $pg.external.existingSecretName }}
{{- $pg.external.existingSecretName }}
{{- else }}
{{- include "langsmith.agentFeatures.fullname" . }}-postgres
{{- end }}
{{- end -}}

{{/*
Redis secret name for a given product.
Usage: include "langsmith.agentFeatures.redisSecretName" (dict "root" . "product" "fleet")
*/}}
{{- define "langsmith.agentFeatures.redisSecretName" -}}
{{- $root := index . "root" }}
{{- $product := index . "product" }}
{{- $redis := (index $root.Values $product).redis }}
{{- if $redis.external.existingSecretName }}
{{- $redis.external.existingSecretName }}
{{- else }}
{{- include "langsmith.agentFeatures.fullname" . }}-redis
{{- end }}
{{- end -}}

{{/*
FQDN for an agent feature's api-server Service (used by frontend nginx proxy_pass).
Usage: include "langsmith.agentFeatures.apiServerK8sServiceName" (dict "root" . "product" "fleet")
*/}}
{{- define "langsmith.agentFeatures.apiServerK8sServiceName" -}}
{{- $root := index . "root" }}
{{- $product := index . "product" }}
{{- $feat := index $root.Values $product }}
{{- printf "%s-%s" (include "langsmith.agentFeatures.fullname" .) $feat.apiServer.name }}
{{- end -}}

{{/*
URL path prefix for agent feature routes (handles basePath).
*/}}
{{- define "langsmith.agentFeatures.agentPathPrefix" -}}
{{- $root := index . "root" }}
{{- $segment := index . "segment" }}
{{- $bp := trimAll "/" (default "" $root.Values.config.basePath) -}}
{{- if $bp -}}/{{ $bp }}/agents/{{ $segment }}{{- else -}}/agents/{{ $segment }}{{- end -}}
{{- end -}}

{{/*
Extra env vars for fleet api-server and queue pods.
*/}}
{{- define "langsmith.fleet.extraEnv" -}}
{{- $root := index . "root" -}}
{{- $componentName := index . "component" -}}
{{- $feature := $root.Values.fleet -}}
{{- $component := index $feature $componentName -}}
{{- $out := list
  (dict "name" "PORT" "value" (toString $component.containerPort))
  (dict "name" "POSTGRES_URI" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.agentFeatures.postgresSecretName" (dict "root" $root "product" "fleet")) "key" "postgres_connection_url")))
  (dict "name" "REDIS_URI" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.agentFeatures.redisSecretName" (dict "root" $root "product" "fleet")) "key" "redis_connection_url")))
  (dict "name" "LANGSMITH_LICENSE_REQUIRED_CLAIMS" "value" "agent_builder_enabled")
  (dict "name" "SSRF_ALLOW_PRIVATE_IPS_MCP_SERVERS" "value" "true")
  (dict "name" "SSRF_ALLOW_PRIVATE_IPS_TOOLS" "value" "true")
  (dict "name" "SSRF_ALLOW_K8S_INTERNAL" "value" "true")
-}}
{{- if $feature.postgres.external.iamProvider -}}
{{- $out = append $out (dict "name" "AGENT_POSTGRES_IAM_AUTH_PROVIDER" "value" $feature.postgres.external.iamProvider) -}}
{{- end -}}
{{- if $feature.redis.external.iamProvider -}}
{{- $out = append $out (dict "name" "AGENT_REDIS_IAM_AUTH_PROVIDER" "value" $feature.redis.external.iamProvider) -}}
{{- end -}}
{{- if and (eq $componentName "apiServer") $feature.queue.enabled -}}
{{- $out = append $out (dict "name" "N_JOBS_PER_WORKER" "value" "0") -}}
{{- else -}}
{{- $out = append $out (dict "name" "N_JOBS_PER_WORKER" "value" (toString $feature.queue.numberOfJobsPerWorker)) -}}
{{- end -}}
{{- if $feature.enableTracing }}
{{- $out = append $out (dict "name" "TENANT_AWARE_TRACING_ENABLED" "value" "true") }}
{{- end }}
{{- if $feature.agentAccessToken.enabled -}}
{{- $out = concat $out (list
  (dict "name" "FLEET_AGENT_ACCESS_TOKEN_ENABLED" "value" "true")
  (dict "name" "FLEET_AGENT_ACCESS_TOKEN_DEPLOYMENT_ID" "value" (include "langsmith.fleet.deploymentId" $root))
  (dict "name" "FLEET_AGENT_AUTH_POD_TOKEN_PATH" "value" "/var/run/secrets/agent-auth/token")
  (dict "name" "FLEET_AGENT_ACCESS_TOKEN_IN_CLUSTER_HTTP_ENABLED" "value" "true")
  (dict "name" "CLUSTER_DOMAIN" "value" $root.Values.clusterDomain)
) -}}
{{- with $feature.agentAccessToken.egressAudience -}}
{{- $out = append $out (dict "name" "FLEET_AGENT_ACCESS_TOKEN_EGRESS_AUDIENCE" "value" .) -}}
{{- end -}}
{{- end -}}
{{- $out = concat $out (include "langsmith.fleet.egressProxyEnv" $root | fromYamlArray) }}
{{- toYaml $out }}
{{- end -}}

{{- define "langsmith.fleet.agentAccessTokenEnabled" -}}
{{- and .Values.fleet.enabled .Values.fleet.agentAccessToken.enabled -}}
{{- end -}}

{{- define "langsmith.podIdentityEnabled" -}}
{{- and .Values.config.deployment.enabled .Values.operator.enabled (.Values.config.deployment.podIdentityEnabled | default false) -}}
{{- end -}}

{{- define "langsmith.agentAccessTokenEnabled" -}}
{{- or (eq (include "langsmith.fleet.agentAccessTokenEnabled" .) "true") (eq (include "langsmith.podIdentityEnabled" .) "true") -}}
{{- end -}}

{{- define "langsmith.agentAccessTokenSwitch" -}}
{{- if eq (include "langsmith.fleet.agentAccessTokenEnabled" .) "true" -}}
name: fleet.agentAccessToken.enabled
pods: "Fleet's"
{{- else -}}
name: config.deployment.podIdentityEnabled
pods: "deployments'"
{{- end -}}
{{- end -}}

{{- define "langsmith.agentAccessToken.validateSigningJwks" -}}
{{- $setting := .setting -}}
{{- $keys := (fromJson (.jwks | default "{}")).keys -}}
{{- if not (and (kindIs "slice" $keys) $keys) -}}
{{- fail (printf "%s needs config.signingJwks: a JSON Web Key Set with an Ed25519 key 0 and an RSA key after it. With config.existingSecretName or config.disableSecretCreation, put it in your Secret under langsmith_signing_jwks instead." $setting) -}}
{{- end -}}
{{- $keyZero := first $keys -}}
{{- if not (and (kindIs "map" $keyZero) (eq (get $keyZero "kty") "OKP") (eq (get $keyZero "crv") "Ed25519") (get $keyZero "d")) -}}
{{- fail "Key 0 of config.signingJwks must be an Ed25519 private key: it signs LangSmith's own tokens. Put RSA keys after it." -}}
{{- end -}}
{{- $signingKey := dict -}}
{{- range rest $keys -}}
{{- if and (not $signingKey) (kindIs "map" .) (eq (get . "kty") "RSA") -}}
{{- $signingKey = . -}}
{{- end -}}
{{- end -}}
{{- if not $signingKey -}}
{{- fail (printf "%s needs an RSA key after key 0 in config.signingJwks: the first one signs agent access tokens." $setting) -}}
{{- end -}}
{{- if not (and (get $signingKey "kid") (get $signingKey "d") (eq (get $signingKey "alg" | default "RS256") "RS256") (eq (get $signingKey "use" | default "sig") "sig")) -}}
{{- fail "The first RSA key after key 0 in config.signingJwks signs agent access tokens, so it needs a kid and its private part, and alg RS256 and use sig when they are set." -}}
{{- end -}}
{{- end -}}

{{- define "langsmith.managedToolsEndpoint" -}}
{{- printf "%s/v1/managed-tools" (include "langsmith.platformBackendEndpoint" .) -}}
{{- end -}}

{{- define "langsmith.fleet.serviceAccountNames" -}}
{{- $names := dict "apiServer" (include "fleetApiServer.serviceAccountName" .) -}}
{{- if .Values.fleet.queue.enabled -}}
{{- $_ := set $names "queue" (include "fleetQueue.serviceAccountName" .) -}}
{{- end -}}
{{- toYaml $names -}}
{{- end -}}

{{- define "langsmith.fleet.deploymentId" -}}
{{- $hash := sha256sum (printf "%s/%s" (.Values.namespace | default .Release.Namespace) .Release.Name) -}}
{{- printf "%s-%s-8%s-8%s-%s" (substr 0 8 $hash) (substr 8 12 $hash) (substr 12 15 $hash) (substr 15 18 $hash) (substr 18 30 $hash) -}}
{{- end -}}

{{- define "langsmith.fleet.agentAccessTokenServiceAccounts" -}}
{{- $deploymentId := include "langsmith.fleet.deploymentId" . -}}
{{- $accounts := dict -}}
{{- range $username := include "langsmith.fleet.agentAccessTokenWorkloads" . | fromJson | keys -}}
{{- $_ := set $accounts $username $deploymentId -}}
{{- end -}}
{{- toJson $accounts -}}
{{- end -}}

{{- define "langsmith.fleet.agentAccessTokenWorkloads" -}}
{{- $namespace := .Values.namespace | default .Release.Namespace -}}
{{- $fleet := include "langsmith.agentFeatures.fullname" (dict "root" . "product" "fleet") -}}
{{- $workloads := dict -}}
{{- range $component, $serviceAccount := include "langsmith.fleet.serviceAccountNames" . | fromYaml -}}
{{- $_ := set $workloads (printf "system:serviceaccount:%s:%s" $namespace $serviceAccount) (printf "%s-%s" $fleet (index $.Values.fleet $component).name) -}}
{{- end -}}
{{- toJson $workloads -}}
{{- end -}}

{{- define "langsmith.platformBackend.podTokenReviewName" -}}
{{- printf "%s-%s-pod-token-review" (.Values.namespace | default .Release.Namespace) (include "langsmith.fullname" .) -}}
{{- end -}}

{{- define "langsmith.platformBackend.podTokenReviewMetadata" -}}
name: {{ include "langsmith.platformBackend.podTokenReviewName" . }}
labels:
  {{- include "langsmith.labels" . | nindent 2 }}
  {{- with .Values.platformBackend.rbac.labels }}
    {{- toYaml . | nindent 2 }}
  {{- end }}
annotations:
  {{- include "langsmith.annotations" . | nindent 2 }}
  {{- with .Values.platformBackend.rbac.annotations }}
    {{- toYaml . | nindent 2 }}
  {{- end }}
{{- end -}}

{{- define "langsmith.fleet.agentAccessTokenVolumes" -}}
{{- $volumes := list -}}
{{- if .Values.fleet.agentAccessToken.enabled -}}
{{- $podToken := dict "audience" (printf "%s/v1/agent-auth" (include "langsmith.oauthAsIssuer" .)) "expirationSeconds" 600 "path" "token" -}}
{{- $volumes = append $volumes (dict "name" "agent-auth-pod-token" "projected" (dict "sources" (list (dict "serviceAccountToken" $podToken)))) -}}
{{- end -}}
{{ $volumes | toYaml }}
{{- end -}}

{{- define "langsmith.fleet.agentAccessTokenVolumeMounts" -}}
{{- $mounts := list -}}
{{- if .Values.fleet.agentAccessToken.enabled -}}
{{- $mounts = append $mounts (dict "name" "agent-auth-pod-token" "mountPath" "/var/run/secrets/agent-auth" "readOnly" true) -}}
{{- end -}}
{{ $mounts | toYaml }}
{{- end -}}

{{/*
Proxy env for the Fleet runtime, tool server and trigger server pods. With config.customCa, the clients that ignore SSL_CERT_FILE (requests and httplib2) get the same bundle.
*/}}
{{- define "langsmith.fleet.egressProxyEnv" -}}
{{- $proxy := .Values.fleet.egressProxy | default dict -}}
{{- if $proxy.url -}}
{{- $noProxy := list "localhost" "127.0.0.1" (printf ".svc.%s" .Values.clusterDomain) -}}
{{- if .Values.config.hostname -}}
{{- $noProxy = append $noProxy (urlParse (include "langsmith.hostnameWithProtocol" .)).hostname -}}
{{- end -}}
{{- $noProxy = concat $noProxy ($proxy.noProxy | default list) -}}
- name: HTTPS_PROXY
  valueFrom:
    configMapKeyRef:
      name: {{ include "langsmith.fullname" . }}-config
      key: FLEET_EGRESS_PROXY_URL
- name: NO_PROXY
  value: {{ join "," $noProxy | quote }}
{{- if and .Values.config.customCa.secretName .Values.config.customCa.secretKey }}
- name: REQUESTS_CA_BUNDLE
  value: /etc/ssl/certs/custom-ca-certificates.crt
- name: HTTPLIB2_CA_CERTS
  value: /etc/ssl/certs/custom-ca-certificates.crt
{{- end }}
{{- end -}}
{{- end -}}

{{/*
Extra env vars for insights api-server and queue pods.
*/}}
{{- define "langsmith.insights.extraEnv" -}}
{{- $root := index . "root" -}}
{{- $componentName := index . "component" -}}
{{- $feature := $root.Values.engineInsightsAgent -}}
{{- $component := index $feature $componentName -}}
{{- $out := list
  (dict "name" "PORT" "value" (toString $component.containerPort))
  (dict "name" "POSTGRES_URI" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.agentFeatures.postgresSecretName" (dict "root" $root "product" "engineInsightsAgent")) "key" "postgres_connection_url")))
  (dict "name" "REDIS_URI" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.agentFeatures.redisSecretName" (dict "root" $root "product" "engineInsightsAgent")) "key" "redis_connection_url")))
  (dict "name" "LANGSMITH_TRACING" "value" "false")
-}}
{{- if $feature.postgres.external.iamProvider -}}
{{- $out = append $out (dict "name" "AGENT_POSTGRES_IAM_AUTH_PROVIDER" "value" $feature.postgres.external.iamProvider) -}}
{{- end -}}
{{- if $feature.redis.external.iamProvider -}}
{{- $out = append $out (dict "name" "AGENT_REDIS_IAM_AUTH_PROVIDER" "value" $feature.redis.external.iamProvider) -}}
{{- end -}}
{{- if $root.Values.engine.enabled -}}
{{- $out = append $out (dict "name" "ENGINE_INTELLIGENCE_BASE_URL" "value" $root.Values.engine.intelligenceBaseUrl) -}}
{{- $out = append $out (dict "name" "ISSUES_AGENT_ENCRYPTION_KEY" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.secretsName" $root) "key" "engine_encryption_key" "optional" $root.Values.config.disableSecretCreation))) -}}
{{- $out = append $out (dict "name" "ISSUES_AGENT_ENCRYPTION_KEY_PREVIOUS" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.secretsName" $root) "key" "engine_encryption_key_previous" "optional" true))) -}}
{{- $out = append $out (dict "name" "ISSUES_AGENT_X_SERVICE_AUTH_JWT_SECRET" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.secretsName" $root) "key" "engine_usage_signing_secret" "optional" $root.Values.config.disableSecretCreation))) -}}
{{- $out = append $out (dict "name" "ISSUES_AGENT_SANDBOX_TENANT_ID" "value" $root.Values.engine.sandboxTenantId) -}}
{{- $out = append $out (dict "name" "LANGSMITH_SANDBOX_ENDPOINT" "value" (printf "http://%s-%s.%s.svc.%s:%v/v2/sandboxes" (include "langsmith.fullname" $root) $root.Values.platformBackend.name (default $root.Release.Namespace $root.Values.namespace) $root.Values.clusterDomain $root.Values.platformBackend.service.port)) -}}
{{- end -}}
{{- if and (eq $componentName "apiServer") $feature.queue.enabled -}}
{{- $out = append $out (dict "name" "N_JOBS_PER_WORKER" "value" "0") -}}
{{- else -}}
{{- $out = append $out (dict "name" "N_JOBS_PER_WORKER" "value" (toString $feature.queue.numberOfJobsPerWorker)) -}}
{{- end -}}
{{- toYaml $out }}
{{- end -}}

{{/*
Extra env vars for polly api-server and queue pods.
*/}}
{{- define "langsmith.polly.extraEnv" -}}
{{- $root := index . "root" -}}
{{- $componentName := index . "component" -}}
{{- $feature := $root.Values.polly -}}
{{- $component := index $feature $componentName -}}
{{- $ns := $root.Values.namespace | default $root.Release.Namespace -}}
{{- $cd := $root.Values.clusterDomain -}}
{{- $backend := printf "http://%s-%s.%s.svc.%s:%v" (include "langsmith.fullname" $root) $root.Values.backend.name $ns $cd $root.Values.backend.service.port -}}
{{- $out := list
  (dict "name" "PORT" "value" (toString $component.containerPort))
  (dict "name" "POSTGRES_URI" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.agentFeatures.postgresSecretName" (dict "root" $root "product" "polly")) "key" "postgres_connection_url")))
  (dict "name" "REDIS_URI" "valueFrom" (dict "secretKeyRef" (dict "name" (include "langsmith.agentFeatures.redisSecretName" (dict "root" $root "product" "polly")) "key" "redis_connection_url")))
  (dict "name" "LANGSMITH_ENDPOINT" "value" $backend)
  (dict "name" "LANGSMITH_DISABLE_RUN_COMPRESSION" "value" "true")
  (dict "name" "LANGSMITH_TRACING" "value" (ternary "false" "true" $feature.enableTracing))
-}}
{{- if $feature.postgres.external.iamProvider -}}
{{- $out = append $out (dict "name" "AGENT_POSTGRES_IAM_AUTH_PROVIDER" "value" $feature.postgres.external.iamProvider) -}}
{{- end -}}
{{- if $feature.redis.external.iamProvider -}}
{{- $out = append $out (dict "name" "AGENT_REDIS_IAM_AUTH_PROVIDER" "value" $feature.redis.external.iamProvider) -}}
{{- end -}}
{{- if and (eq $componentName "apiServer") $feature.queue.enabled -}}
{{- $out = append $out (dict "name" "N_JOBS_PER_WORKER" "value" "0") -}}
{{- else -}}
{{- $out = append $out (dict "name" "N_JOBS_PER_WORKER" "value" (toString $feature.queue.numberOfJobsPerWorker)) -}}
{{- end -}}
{{- toYaml $out }}
{{- end -}}

{{/*
Appends an env var unless the list already sets it, so a value from commonEnv
or extraEnv wins. Args: env (list), name, value.
*/}}
{{- define "langsmith.envDefault" -}}
{{- $env := .env -}}
{{- $name := .name -}}
{{- $found := false -}}
{{- range $env -}}
{{- if eq .name $name -}}
{{- $found = true -}}
{{- end -}}
{{- end -}}
{{- if not $found -}}
{{- $env = append $env (dict "name" $name "value" .value) -}}
{{- end -}}
{{- toYaml $env -}}
{{- end }}

{{/* Fail on duplicate keys in the inputted list of environment variables */}}
{{- define "langsmith.detectDuplicates" -}}
{{- $inputList := . -}}
{{- $keyCounts := dict -}}
{{- $duplicates := list -}}

{{- range $i, $val := $inputList }}
  {{- $key := $val.name -}}
  {{- if hasKey $keyCounts $key }}
    {{- $_ := set $keyCounts $key (add (get $keyCounts $key) 1) -}}
  {{- else }}
    {{- $_ := set $keyCounts $key 1 -}}
  {{- end }}
  {{- if gt (get $keyCounts $key) 1 }}
    {{- $duplicates = append $duplicates $key -}}
  {{- end }}
{{- end }}

{{- if gt (len $duplicates) 0 }}
  {{ fail (printf "Duplicate keys detected: %v" $duplicates) }}
{{- end }}
{{- end -}}

{{/*
Env list for a SmithDB container. Operator env (commonEnv, extraEnv) takes precedence over
chart env: a chart entry with the same name is omitted. The same name in both commonEnv and
extraEnv fails the render. Emitted as commonEnv, chart, extraEnv; only $(VAR) references
depend on the order.
Args: chart, commonEnv, extraEnv (optional lists).
*/}}
{{- define "langsmith.mergeEnv" -}}
{{- $commonEnv := default list .commonEnv -}}
{{- $extraEnv := default list .extraEnv -}}
{{- $operatorEnv := concat $commonEnv $extraEnv -}}
{{- include "langsmith.detectDuplicates" $operatorEnv -}}
{{- $overridden := list -}}
{{- range $operatorEnv -}}
{{- $overridden = append $overridden .name -}}
{{- end -}}
{{- $chart := list -}}
{{- range default list .chart -}}
{{- if not (has .name $overridden) -}}
{{- $chart = append $chart . -}}
{{- end -}}
{{- end -}}
{{- toYaml (concat $commonEnv $chart $extraEnv) -}}
{{- end -}}

{{- define "langsmith.checksumAnnotations"}}
checksum/config: {{ include (print $.Template.BasePath "/config-map.yaml") . | sha256sum }}
{{- if .Values.frontend.enabled }}
checksum/frontend-config: {{ include (print $.Template.BasePath "/frontend/config-map.yaml") . | sha256sum }}
{{- end }}
{{- if not .Values.config.existingSecretName }}
checksum/secrets: {{ include (print $.Template.BasePath "/secrets.yaml") . | sha256sum }}
{{- end }}
{{- if not .Values.redis.external.existingSecretName }}
checksum/redis: {{ include (print $.Template.BasePath "/redis/secrets.yaml") . | sha256sum }}
{{- end }}
{{- if not .Values.postgres.external.existingSecretName }}
checksum/postgres: {{ include (print $.Template.BasePath "/postgres/secrets.yaml") . | sha256sum }}
{{- end }}
{{- if and .Values.clickhouse.enabled (not .Values.clickhouse.external.existingSecretName) }}
checksum/clickhouse: {{ include (print $.Template.BasePath "/clickhouse/secrets.yaml") . | sha256sum }}
{{- end }}
{{- end }}

{{/*
Creates the image reference used for Langsmith deployments. If registry is specified, concatenate it, along with a '/'.
*/}}
{{- define "langsmith.image" -}}
{{- $imageConfig := index .Values.images .component -}}
{{- if .Values.images.registry -}}
{{ .Values.images.registry }}/{{ $imageConfig.repository }}:{{ $imageConfig.tag | default .Chart.AppVersion }}
{{- else -}}
{{ $imageConfig.repository }}:{{ $imageConfig.tag | default .Chart.AppVersion }}
{{- end -}}

{{- end -}}

{{- define "langsmith.tlsVolumeMounts" -}}
{{- $mounts := list -}}
{{- if and .Values.config.customCa.secretName .Values.config.customCa.secretKey -}}
{{- $mounts = append $mounts (dict "name" "langsmith-custom-ca" "mountPath" "/etc/ssl/certs/custom-ca-certificates.crt" "subPath" "ca-certificates.crt" "readOnly" true) -}}
{{- end -}}
{{- if .Values.redis.external.clientCert.secretName -}}
{{- $mounts = append $mounts (dict "name" "redis-client-cert" "mountPath" "/etc/redis/certs" "readOnly" true) -}}
{{- end -}}
{{- if .Values.postgres.external.clientCert.secretName -}}
{{- $mounts = append $mounts (dict "name" "postgres-client-cert" "mountPath" "/etc/postgres/certs" "readOnly" true) -}}
{{- end -}}
{{- if and .Values.clickhouse.enabled .Values.clickhouse.external.clientCert.secretName -}}
{{- $mounts = append $mounts (dict "name" "clickhouse-client-cert" "mountPath" "/etc/clickhouse/certs" "readOnly" true) -}}
{{- end -}}
{{ $mounts | toYaml }}
{{- end -}}

{{- define "langsmith.tlsVolumes" -}}
{{- $volumes := list -}}
{{- if and .Values.config.customCa.secretName .Values.config.customCa.secretKey -}}
{{- $volumes = append $volumes (dict "name" "langsmith-custom-ca" "secret" (dict "secretName" .Values.config.customCa.secretName "items" (list (dict "key" .Values.config.customCa.secretKey "path" "ca-certificates.crt")))) -}}
{{- end -}}
{{- if .Values.redis.external.clientCert.secretName -}}
{{- $volumes = append $volumes (dict "name" "redis-client-cert" "secret" (dict "secretName" .Values.redis.external.clientCert.secretName "items" (list (dict "key" .Values.redis.external.clientCert.certSecretKey "path" "client.crt" "mode" 0644) (dict "key" .Values.redis.external.clientCert.keySecretKey "path" "client.key" "mode" 0640)))) -}}
{{- end -}}
{{- if .Values.postgres.external.clientCert.secretName -}}
{{- $volumes = append $volumes (dict "name" "postgres-client-cert" "secret" (dict "secretName" .Values.postgres.external.clientCert.secretName "items" (list (dict "key" .Values.postgres.external.clientCert.certSecretKey "path" "client.crt" "mode" 0644) (dict "key" .Values.postgres.external.clientCert.keySecretKey "path" "client.key" "mode" 0640)))) -}}
{{- end -}}
{{- if and .Values.clickhouse.enabled .Values.clickhouse.external.clientCert.secretName -}}
{{- $volumes = append $volumes (dict "name" "clickhouse-client-cert" "secret" (dict "secretName" .Values.clickhouse.external.clientCert.secretName "items" (list (dict "key" .Values.clickhouse.external.clientCert.certSecretKey "path" "client.crt" "mode" 0644) (dict "key" .Values.clickhouse.external.clientCert.keySecretKey "path" "client.key" "mode" 0640)))) -}}
{{- end -}}
{{ $volumes | toYaml }}
{{- end -}}

{{/*
Strip protocol (http://, https://, etc.) from hostname
*/}}
{{- define "langsmith.hostnameWithoutProtocol" -}}
{{- if .Values.config.hostname -}}
{{- regexReplaceAll "^[a-zA-Z][a-zA-Z0-9+.-]*://" .Values.config.hostname "" -}}
{{- end -}}
{{- end -}}

{{/*
Frontend origin for user-facing redirects (LANGSMITH_URL), scheme stripped.
Falls back to config.hostname when config.frontendHostname is unset.
*/}}
{{- define "langsmith.frontendHostnameWithoutProtocol" -}}
{{- $host := .Values.config.frontendHostname | default .Values.config.hostname -}}
{{- if $host -}}
{{- regexReplaceAll "^[a-zA-Z][a-zA-Z0-9+.-]*://" $host "" -}}
{{- end -}}
{{- end -}}

{{/*
The sandbox-host release this install deploys or expects: the host image tag.
For version-skew reporting; unlike the backfill check's LANGSMITH_APP_VERSION
(the chart appVersion), this follows a pinned host tag.
*/}}
{{- define "langsmith.sandboxes.hostImageTag" -}}
{{- .Values.images.sandboxHostImage.tag | default .Chart.AppVersion -}}
{{- end -}}

{{/*
Secret keys for the sandbox service-auth secret. The chart-managed Secret
stores dedicated keys; an existing Secret keeps api_key_salt unless told
otherwise, because a secretKeyRef cannot fall back to another key.
*/}}
{{- define "langsmith.sandboxes.serviceAuthSecretKey" -}}
{{- $serviceAuth := .Values.sandboxes.serviceAuth | default dict -}}
{{- if or .Values.config.existingSecretName .Values.config.disableSecretCreation -}}
{{- $serviceAuth.secretKey | default "api_key_salt" -}}
{{- else -}}
sandbox_service_auth_secret
{{- end -}}
{{- end -}}

{{- define "langsmith.sandboxes.serviceAuthPreviousSecretKey" -}}
{{- $serviceAuth := .Values.sandboxes.serviceAuth | default dict -}}
{{- if or .Values.config.existingSecretName .Values.config.disableSecretCreation -}}
{{- $serviceAuth.previousSecretKey | default "" -}}
{{- else if $serviceAuth.previousSecret -}}
sandbox_service_auth_secret_previous
{{- end -}}
{{- end -}}

{{/*
Host portion of sandboxes.serviceUrlBaseUrl.
*/}}
{{- define "langsmith.sandboxes.serviceUrlHost" -}}
{{- if .Values.sandboxes.serviceUrlBaseUrl -}}
{{- regexReplaceAll "^https?://" .Values.sandboxes.serviceUrlBaseUrl "" -}}
{{- end -}}
{{- end -}}

{{/*
Sandbox proxy CA secret name in the LangSmith release namespace.
*/}}
{{- define "langsmith.sandboxes.proxyCaSecretName" -}}
{{- if eq .Values.sandboxes.proxyCa.mode "existingSecret" -}}
{{- .Values.sandboxes.proxyCa.existingSecretName -}}
{{- else -}}
{{- default "smithbox-proxy-ca" .Values.sandboxes.proxyCa.secretName -}}
{{- end -}}
{{- end -}}

{{/*
In-cluster platform-backend URL. Also rendered as GO_ENDPOINT in the shared ConfigMap.
*/}}
{{- define "langsmith.platformBackendEndpoint" -}}
{{- printf "http://%s-%s.%s.svc.%s:%v" (include "langsmith.fullname" .) .Values.platformBackend.name (.Values.namespace | default .Release.Namespace) .Values.clusterDomain .Values.platformBackend.service.port -}}
{{- end -}}

{{/*
Name for the JuiceFS config Secret.
*/}}
{{- define "langsmith.sandboxes.juicefsConfigSecretName" -}}
{{- default (printf "%s-juicefs-config" (include "langsmith.fullname" .)) .Values.sandboxes.juicefs.existingSecretName | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Rendered JuiceFS config Secret data for chart-managed sandbox volumes.
*/}}
{{- define "langsmith.sandboxes.juicefsConfigSecretData" -}}
{{- $juicefsRedis := .Values.sandboxes.juicefs.redis | default dict -}}
name: {{ .Values.sandboxes.juicefs.name | quote }}
metaurl: {{ $juicefsRedis.metaURL | quote }}
storage: {{ .Values.sandboxes.juicefs.storage | quote }}
bucket: {{ .Values.sandboxes.juicefs.bucket | quote }}
{{- if eq .Values.sandboxes.juicefs.storage "wasb" }}
access-key: {{ .Values.sandboxes.juicefs.storageAccountName | quote }}
{{- end }}
{{- end -}}

{{/*
Checksum for the JuiceFS config Secret known to Helm. Existing Secrets use
the Secret name only because Helm cannot safely hash live external Secret data.
*/}}
{{- define "langsmith.sandboxes.juicefsConfigSecretChecksum" -}}
{{- if .Values.sandboxes.juicefs.existingSecretName -}}
{{- $key := printf "existing:%s" (include "langsmith.sandboxes.juicefsConfigSecretName" .) -}}
{{- with .Values.sandboxes.juicefs.existingSecretRevision }}{{ $key = printf "%s:%s" $key . }}{{ end -}}
{{- $key | sha256sum -}}
{{- else -}}
{{- include "langsmith.sandboxes.juicefsConfigSecretData" . | sha256sum -}}
{{- end -}}
{{- end -}}

{{/*
Sandbox service account names.
*/}}
{{- define "langsmith.sandboxes.sandboxHostServiceAccountName" -}}
{{- if .Values.sandboxes.sandboxHost.serviceAccount.create -}}
{{- default (printf "%s-%s" (include "langsmith.fullname" .) .Values.sandboxes.sandboxHost.name) .Values.sandboxes.sandboxHost.serviceAccount.name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- default "default" .Values.sandboxes.sandboxHost.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{/*
Minimal environment for the JuiceFS formatter. The sandbox-host binary imports
LangSmith configuration at process startup, but formatting does not need the
application ConfigMap or its secret-backed settings.
*/}}
{{- define "langsmith.sandboxes.juicefsFormatJobEnv" -}}
- name: LANGCHAIN_ENV
  valueFrom:
    configMapKeyRef:
      name: {{ include "langsmith.fullname" . }}-config
      key: LANGCHAIN_ENV
{{- with (.Values.sandboxes.juicefs.redis | default dict).iamAuthProvider }}
- name: SANDBOX_HOST_JUICEFS_REDIS_IAM_AUTH_PROVIDER
  value: {{ . | quote }}
{{- end }}
{{- /* Like sandbox-host, so the formatter verifies a Redis signed by a private CA. */}}
{{- if and .Values.config.customCa.secretName .Values.config.customCa.secretKey }}
- name: SSL_CERT_FILE
  value: /etc/ssl/certs/custom-ca-certificates.crt
{{- end }}
{{- end -}}

{{/*
Name for the immutable JuiceFS format Job. Include every value used in its pod
template so Helm creates a new Job instead of attempting to patch one.
*/}}
{{- define "langsmith.sandboxes.juicefsFormatJobName" -}}
{{- $juicefsFormatJob := .Values.sandboxes.juicefsFormatJob -}}
{{- $inputs := dict
  "chartVersion" .Chart.Version
  "config" (include "langsmith.sandboxes.juicefsConfigSecretChecksum" .)
  "image" (include "langsmith.image" (dict "Values" .Values "Chart" .Chart "component" "sandboxHostImage"))
  "pullPolicy" .Values.images.sandboxHostImage.pullPolicy
  "pullSecrets" .Values.images.imagePullSecrets
  "env" (include "langsmith.sandboxes.juicefsFormatJobEnv" .)
  "tlsVolumes" (include "langsmith.tlsVolumes" .)
  "tlsVolumeMounts" (include "langsmith.tlsVolumeMounts" .)
  "labels" $juicefsFormatJob.labels
  "annotations" $juicefsFormatJob.annotations
  "podSecurityContext" (include "langsmith.podSecurityContext" (dict "Values" .Values "componentSecurityContext" $juicefsFormatJob.podSecurityContext))
  "securityContext" $juicefsFormatJob.securityContext
  "resources" $juicefsFormatJob.resources
  "serviceAccount" (include "langsmith.sandboxes.sandboxHostServiceAccountName" .)
  "nodeSelector" (default .Values.sandboxes.sandboxHost.deployment.nodeSelector $juicefsFormatJob.nodeSelector)
  "tolerations" (default .Values.sandboxes.sandboxHost.deployment.tolerations $juicefsFormatJob.tolerations)
  "affinity" $juicefsFormatJob.affinity
-}}
{{- printf "%s-juicefs-format-%s" (include "langsmith.fullname" .) (toJson $inputs | sha256sum | trunc 8) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Return a hostname as an absolute URL.
If no scheme is provided, default to https://, except localhost-style hosts
which default to http:// for local development.
*/}}
{{- define "langsmith.urlWithProtocol" -}}
{{- if . -}}
  {{- $hostname := . -}}
  {{- if regexMatch "^[a-zA-Z][a-zA-Z0-9+.-]*://" $hostname -}}
    {{- $hostname -}}
  {{- else if regexMatch "^(localhost|127\\.0\\.0\\.1|\\[::1\\])(?::[0-9]+)?(?:/.*)?$" $hostname -}}
    {{- printf "http://%s" $hostname -}}
  {{- else -}}
    {{- printf "https://%s" $hostname -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{- define "langsmith.hostnameWithProtocol" -}}
{{- include "langsmith.urlWithProtocol" .Values.config.hostname -}}
{{- end -}}

{{/* Absolute public UI URL for Trigger Server's browser redirects. */}}
{{- define "langsmith.frontendUrl" -}}
{{- include "langsmith.urlWithProtocol" (.Values.config.frontendHostname | default .Values.config.hostname) }}{{- with .Values.config.basePath }}/{{ . }}{{- end }}
{{- end -}}

{{/*
Public API base: scheme, host, any base path, and the /api prefix. Derived from
config.hostname; relative when unset so browser callers use their own origin. Equal to the
OAuth issuer today, but kept separate so either can change on its own.
*/}}
{{- define "langsmith.publicApiEndpoint" -}}
{{- include "langsmith.hostnameWithProtocol" . }}{{- with .Values.config.basePath }}/{{ . }}{{- end }}/api
{{- end -}}

{{/*
Public callback URL for Agent Auth OAuth connections. OAuth providers must be
able to reach this URL, so it must use the configured public hostname rather
than the internal Kubernetes service endpoint.
*/}}
{{- define "langsmith.agentAuthOAuthCallbackUrl" -}}
{{- include "langsmith.publicApiEndpoint" . }}/v1/agent-auth/oauth/callback
{{- end -}}

{{/* Public API base shared by Trigger webhooks and managed channel callbacks. */}}
{{- define "langsmith.triggerServerPublicUrl" -}}
{{- include "langsmith.publicApiEndpoint" . }}/v1
{{- end -}}

{{/*
OAuth Authorization Server issuer URL advertised to remote MCP clients.
Derived from <hostnameWithProtocol>[/basePath]/api. The /api path is fixed because the
frontend nginx routes are hardcoded to it; host and scheme come from config.hostname.
*/}}
{{- define "langsmith.oauthAsIssuer" -}}
{{- include "langsmith.hostnameWithProtocol" . }}{{- with .Values.config.basePath }}/{{ . }}{{- end }}/api
{{- end -}}

{{/*
Public URL for the default Agent Builder MCP server.
Served through the frontend at /mcp (or /<basePath>/mcp).
*/}}
{{- define "langsmith.defaultMcpServerUrl" -}}
{{- if and (or .Values.config.agentBuilder.enabled .Values.fleet.enabled) .Values.config.hostname -}}
  {{- $baseURL := include "langsmith.hostnameWithProtocol" . | trimSuffix "/" -}}
  {{- $basePath := trimAll "/" (default "" .Values.config.basePath) -}}
  {{- if $basePath -}}
    {{- printf "%s/%s/mcp" $baseURL $basePath -}}
  {{- else -}}
    {{- printf "%s/mcp" $baseURL -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{- define "langsmith.agentBuilderOAuthProviderOrgId" -}}
{{- if or .Values.config.agentBuilder.enabled .Values.fleet.enabled -}}
{{- .Values.config.agentBuilder.oauthProviderOrgId | default .Values.fleet.oauth.providerOrgId -}}
{{- end -}}
{{- end -}}

{{- define "agentBuilderOAuthEnvVars" -}}
{{- $googleOAuth := .Values.config.agentBuilder.oauth.googleOAuthProvider | default .Values.fleet.oauth.googleOAuthProvider }}
{{- $slackOAuth := .Values.config.agentBuilder.oauth.slackOAuthProvider | default .Values.fleet.oauth.slackOAuthProvider }}
{{- $linkedinOAuth := .Values.config.agentBuilder.oauth.linkedinOAuthProvider | default .Values.fleet.oauth.linkedinOAuthProvider }}
{{- $linearOAuth := .Values.config.agentBuilder.oauth.linearOAuthProvider | default .Values.fleet.oauth.linearOAuthProvider }}
{{- $githubOAuth := .Values.config.agentBuilder.oauth.githubOAuthProvider | default .Values.fleet.oauth.githubOAuthProvider }}
{{- $microsoftOAuth := .Values.config.agentBuilder.oauth.microsoftOAuthProvider | default .Values.fleet.oauth.microsoftOAuthProvider }}
{{- $salesforceOAuth := .Values.config.agentBuilder.oauth.salesforceOAuthProvider | default .Values.fleet.oauth.salesforceOAuthProvider }}
{{- if $googleOAuth }}
- name: "GOOGLE_OAUTH_PROVIDER"
  value: {{ $googleOAuth | quote }}
{{- end }}
{{- if $slackOAuth }}
- name: "SLACK_OAUTH_PROVIDER"
  value: {{ $slackOAuth | quote }}
{{- end }}
{{- if $linkedinOAuth }}
- name: "LINKEDIN_OAUTH_PROVIDER"
  value: {{ $linkedinOAuth | quote }}
{{- end }}
{{- if $linearOAuth }}
- name: "LINEAR_OAUTH_PROVIDER"
  value: {{ $linearOAuth | quote }}
{{- end }}
{{- if $githubOAuth }}
- name: "GITHUB_OAUTH_PROVIDER"
  value: {{ $githubOAuth | quote }}
{{- end }}
{{- if $microsoftOAuth }}
- name: "MICROSOFT_OAUTH_PROVIDER"
  value: {{ $microsoftOAuth | quote }}
{{- end }}
{{- if $salesforceOAuth }}
- name: "SALESFORCE_OAUTH_PROVIDER"
  value: {{ $salesforceOAuth | quote }}
{{- end }}
{{- end -}}

{{- define "fleetToolServerEnvVars" -}}
- name: "PORT"
  value: "{{ .Values.fleetToolServer.containerPort }}"
{{- include "agentBuilderOAuthEnvVars" . }}
{{- with include "langsmith.fleet.egressProxyEnv" . }}
{{ . }}
{{- end }}
{{- end -}}

{{- define "fleetTriggerServerEnvVars" -}}
{{- $ns := .Values.namespace | default .Release.Namespace -}}
{{- $cd := .Values.clusterDomain -}}
- name: "PORT"
  value: "{{ .Values.fleetTriggerServer.containerPort }}"
- name: "TRIGGER_SERVER_HOST_API_URL"
  value: {{ include "langsmith.hostBackendUrl" . | quote }}
{{- if .Values.config.hostname }}
- name: TRIGGER_SERVER_PUBLIC_URL
  value: {{ include "langsmith.triggerServerPublicUrl" . | quote }}
- name: LANGSMITH_URL
  value: {{ include "langsmith.frontendUrl" . | quote }}
{{- end }}
{{- if .Values.fleet.enabled }}
{{- $fleetApi := printf "http://%s.%s.svc.%s:%v" (include "langsmith.agentFeatures.apiServerK8sServiceName" (dict "root" . "product" "fleet")) $ns $cd .Values.fleet.apiServer.service.httpPort }}
- name: "LANGGRAPH_API_URL"
  value: {{ $fleetApi | quote }}
- name: "LANGGRAPH_API_URL_PUBLIC"
  value: {{ $fleetApi | quote }}
{{- end }}
{{- include "agentBuilderOAuthEnvVars" . }}
{{- $slackSigningSecret := .Values.config.agentBuilder.oauth.slackSigningSecret | default .Values.fleet.oauth.slackSigningSecret }}
{{- $slackBotId := .Values.config.agentBuilder.oauth.slackBotId | default .Values.fleet.oauth.slackBotId }}
{{- if $slackSigningSecret }}
- name: "SLACK_SIGNING_SECRET"
  value: {{ $slackSigningSecret | quote }}
{{- end }}
{{- if $slackBotId }}
- name: "AGENT_BUILDER_SLACK_BOT_ID"
  value: {{ $slackBotId | quote }}
{{- end }}
{{- with include "langsmith.fleet.egressProxyEnv" . }}
{{ . }}
{{- end }}
{{- end -}}

{{/* Engine dispatch env for smith-go services (platform-backend + ingest-queue asynq worker) when engine is enabled. */}}
{{- define "langsmith.engine.smithGoEnv" -}}
{{- if .Values.engine.enabled }}
- name: FORGE_AGENT_ASSISTANT_ID
  value: "engine"
- name: ISSUES_AGENT_ENCRYPTION_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: engine_encryption_key
      optional: {{ .Values.config.disableSecretCreation }}
- name: ISSUES_AGENT_X_SERVICE_AUTH_JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "langsmith.secretsName" . }}
      key: engine_usage_signing_secret
      optional: {{ .Values.config.disableSecretCreation }}
- name: ISSUES_AGENT_USAGE_SWEEP_CRON_ENABLED
  value: "true"
{{- with .Values.engine.workloadIdentityProviders }}
- name: ENGINE_WORKLOAD_IDENTITY_PROVIDERS
  value: {{ toJson . | quote }}
{{- end }}
{{- end }}
{{- end -}}

{{/* Namespaces outside the release namespace that LangSmith Deployments may be placed in, comma-separated. */}}
{{- define "langsmith.deploymentNamespaces" -}}
{{- $release := .Values.namespace | default .Release.Namespace -}}
{{- $all := list -}}
{{- range $_, $namespaces := (.Values.config.deployment.namespaces | default dict) -}}
{{- $all = concat $all $namespaces -}}
{{- end -}}
{{- without ($all | uniq) $release | sortAlpha | join "," -}}
{{- end -}}

{{/*
The namespaces the operator watches and gets a Role in: operator.watchNamespaces,
or the chart's namespace when that is empty, plus the deployment namespaces. The
chart's listener places deployments only in the chart's namespace and the
deployment namespaces, so the operator gets no cluster-wide access.
*/}}
{{- define "langsmith.operatorWatchNamespaces" -}}
{{- $watch := list -}}
{{- range $ns := splitList "," (.Values.operator.watchNamespaces | default "") -}}
{{- if trim $ns }}{{- $watch = append $watch (trim $ns) }}{{- end -}}
{{- end -}}
{{- if not $watch -}}
{{- $watch = list (.Values.namespace | default .Release.Namespace) -}}
{{- end -}}
{{- if .Values.config.deployment.enabled -}}
{{- $watch = concat $watch (include "langsmith.deploymentNamespaces" . | splitList "," | compact) -}}
{{- end -}}
{{- $watch | uniq | join "," -}}
{{- end -}}

