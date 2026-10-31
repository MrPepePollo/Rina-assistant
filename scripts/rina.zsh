# Hook de zsh: Rina avisa cuando termina un comando largo. Se carga con `source` desde ~/.zshrc.
# RINA_MIN_SECONDS cambia el umbral. Sin Rina abierta, el aviso se descarta sin decir nada.
[[ -o interactive ]] || return 0

zmodload zsh/datetime
autoload -Uz add-zsh-hook

typeset -g _rina_cli="${${(%):-%x}:A:h}/rina_cli.py"
typeset -g _rina_command=""
typeset -g _rina_started=0

_rina_preexec() {
  _rina_command=$1
  _rina_started=$EPOCHSECONDS
}

_rina_precmd() {
  local code=$?
  local started=$_rina_started
  _rina_started=0
  (( started > 0 )) || return 0
  local seconds=$(( EPOCHSECONDS - started ))
  (( seconds >= ${RINA_MIN_SECONDS:-60} )) || return 0
  # El comando va por la entrada estándar para que no aparezca en la lista de procesos.
  print -rn -- "$_rina_command" | "$_rina_cli" notify --code "$code" --seconds "$seconds" --cwd "$PWD" >/dev/null 2>&1 &!
  return 0
}

add-zsh-hook preexec _rina_preexec
# Va primero: otro hook de precmd podría cambiar el código de salida antes de leerlo.
precmd_functions=(_rina_precmd ${precmd_functions:#_rina_precmd})
