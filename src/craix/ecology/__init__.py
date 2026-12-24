"""
Modulo de Analitica de crAIX: entidades de muestreo, esfuerzo, episodios independientes, metricas ecologicas,
georreferenciacion, taxonomia/conservacion y exportacion (SiB Colombia / Darwin Core / Camtrap DP).

Todo se calcula en local con los datos de la carpeta madre. Nada se publica ni se envia a servicios externos
automaticamente: las consultas a fuentes externas (GBIF, lista MADS, UICN...) solo se hacen cuando la persona
pulsa «Actualizar fuentes» y solo envian nombres cientificos, nunca medios ni coordenadas.
"""

SCHEMA_VERSION = 1
