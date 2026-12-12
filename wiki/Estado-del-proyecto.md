# Estado del proyecto

La fuente verificada es `STATUS.md` en la raíz del repo: lo imprime el hook `SessionStart` al abrir
cada sesión del agente, y sólo dice lo que se verificó con un comando.

## Cómo se lee el veredicto

```bash
node scripts/gate.mjs          # el entregable
node scripts/gate.mjs fast     # señal de desarrollo, NO entregable
```

| Estado de una señal | Qué significa |
|---|---|
| ✓ verde | el comando corrió y pasó |
| ✗ rojo | el comando corrió y falló: no se entrega |
| – OMITIDA | el comando no pudo correr (falta una herramienta o un venv). **No es verde** |

## Deuda conocida

Lo que ninguna máquina verifica todavía está escrito en `STATUS.md` → *Deuda conocida* y en
`docs/arnes.md` → *Qué NO verifica ninguna máquina*. Escribirlo es la diferencia entre una deuda
declarada y un agujero tácito.

Ver [[Arnés y proceso de desarrollo]].
