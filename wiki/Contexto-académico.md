# Contexto académico

FraudGuard es el prototipo del **Taller 3** de *Computación distribuida y frameworks para
aplicaciones inteligentes* (maestría, Universidad del Valle). El taller pide llevar un pipeline de ML
de punta a punta — ingesta, limpieza, entrenamiento, API, contenedor, monitoreo — a un problema real
y desplegarlo en la nube.

## El problema

El fraude en pagos digitales en Colombia creció con la adopción de PSE, billeteras (APP) y, desde
2025, **Bre-B** (pagos inmediatos del Banco de la República). Un banco necesita decidir en el
momento de la transacción si la aprueba, pide un segundo factor o la bloquea.

## La restricción que manda

Los datos transaccionales reales están protegidos por la **Ley 1581 de 2012** (habeas data).
Por eso:

- El repo sólo contiene **datos sintéticos** generados con semilla fija (`proyect/data/generate_data.py`).
- El pipeline es agnóstico: basta reemplazar los CSV por datos reales con el mismo esquema.
- Todo corre **offline**: sin `BUCKET` el almacenamiento es disco local. Ninguna prueba necesita AWS.

## Referencia

Toma como guía [josanabr/mlops-project](https://github.com/josanabr/mlops-project) y lo extiende con
champion/challenger, drift por PSI, infraestructura como código y — en este repo — el arnés de
ingeniería que hace que un agente pueda trabajar en él sin romperlo.

Ver [[Alcance y producto]].
