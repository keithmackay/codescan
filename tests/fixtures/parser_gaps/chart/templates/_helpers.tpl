{{/* Synthetic fixture: a define-block helper template. */}}
{{- define "sample.fullname" -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
