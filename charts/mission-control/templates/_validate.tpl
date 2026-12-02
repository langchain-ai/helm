{{/*
The checks behind templates/validate.yaml (see there). A helper so the templates that read these switches can run it first:
Helm renders templates in an order of its own, and a template that reads a wrong value would otherwise stop the render
with a Go template error before the clear message in validate.yaml was reached.
*/}}
{{- define "missionControl.validate" -}}
{{- $config := .Values.config | default dict -}}
{{- $auth := $config.auth | default dict -}}
{{- $flags := dict
    "config.strictReadOnly" $config.strictReadOnly
    "config.allowPrivateTargets" $config.allowPrivateTargets
    "config.auth.enabled" $auth.enabled
    "config.auth.forcePasswordLogin" $auth.forcePasswordLogin
    "backend.serviceAccount.create" ((.Values.backend.serviceAccount | default dict).create)
    "backend.serviceAccount.automountServiceAccountToken" ((.Values.backend.serviceAccount | default dict).automountServiceAccountToken)
    "backend.rbac.create" ((.Values.backend.rbac | default dict).create)
    "frontend.automountServiceAccountToken" .Values.frontend.automountServiceAccountToken
    "diagnostics.persistence.enabled" ((.Values.diagnostics.persistence | default dict).enabled)
    "ingress.enabled" ((.Values.ingress | default dict).enabled) -}}
{{- range $name, $value := $config.features | default dict -}}
{{- $_ := set $flags (printf "config.features.%s" $name) $value -}}
{{- end -}}
{{- range $name, $value := $flags -}}
{{- if and (not (kindIs "invalid" $value)) (not (kindIs "bool" $value)) -}}
{{- fail (printf "%s must be a boolean (true or false), got %s %v. Do not put quotes around it." $name (kindOf $value) (toString $value)) -}}
{{- end -}}
{{- end -}}

{{- /* Mode: one of the three, and consistent with the other switches. */ -}}
{{- $mode := $config.mode | default "" -}}
{{- if not (has $mode (list "" "manage" "observability" "install")) -}}
{{- fail (printf "config.mode must be \"\", \"manage\", \"observability\" or \"install\" (got %q)" $mode) -}}
{{- end -}}
{{- if and (eq $mode "manage") (not ($auth.enabled | default false)) -}}
{{- fail "config.mode=manage requires config.auth.enabled=true; the console can upgrade LangSmith and change its license key, so it must not be open. Set config.auth.enabled=true (kubectl langsmith install --mode manage does this for you)." -}}
{{- end -}}
{{- if and (eq $mode "install") ($config.strictReadOnly | default false) -}}
{{- fail "config.mode=install cannot be combined with config.strictReadOnly=true; install mode needs write access. Use config.mode=observability for a read-only console." -}}
{{- end -}}
{{- if and (eq $mode "install") (not ($auth.enabled | default false)) -}}
{{- fail "config.mode=install requires config.auth.enabled=true; the guided install can deploy software, so the console must not be open. Set config.auth.enabled=true (kubectl langsmith install does this for you)." -}}
{{- end -}}
{{- end }}
