/* crAIX · datos curiosos para las portadas (paujil desvanecido).
   Cada portada toma uno al azar sin repetir hasta agotar la lista, y cambia solo cada 25 s.
   Para agregar o quitar datos basta con editar esta lista. */
(function () {
  "use strict";
  const TIPS = [
    // --- Colombia megadiversa
    "Colombia es el país con más especies de aves del mundo: más de 1.900 registradas.",
    "Colombia es uno de los 17 países megadiversos del planeta.",
    "En Colombia viven más de 500 especies de mamíferos.",
    "Colombia tiene más de 200 especies de murciélagos: cerca de un tercio de sus mamíferos.",
    "En Colombia hay seis especies de felinos silvestres: jaguar, puma, ocelote, margay, tigrillo y yaguarundí.",
    "En Colombia viven más de 30 especies de primates.",
    "El paujil de pico azul (<i>Crax alberti</i>) solo vive en Colombia y está en peligro crítico.",
    "El tití cabeciblanco (<i>Saguinus oedipus</i>) solo vive en el norte de Colombia y está en peligro crítico.",
    "El SiB Colombia publica datos abiertos de biodiversidad que cualquiera puede consultar.",
    "Darwin Core es el estándar internacional para compartir registros biológicos, el mismo que usa el SiB Colombia.",
    // --- Felinos
    "El jaguar (<i>Panthera onca</i>) es el felino más grande de América.",
    "Las manchas del jaguar son únicas en cada individuo: con fotos de ambos costados se puede reconocerlos.",
    "El ocelote también tiene un patrón de manchas único: se usa para estimar cuántos hay en una zona.",
    "El jaguar nada muy bien y puede cazar caimanes y tortugas en los ríos.",
    "El puma es el mamífero terrestre nativo con mayor distribución en América: va de Canadá a la Patagonia.",
    "El margay (<i>Leopardus wiedii</i>) gira los tobillos traseros y puede bajar de los árboles de cabeza.",
    "El yaguarundí es más activo de día que la mayoría de los felinos.",
    "El territorio de un jaguar puede abarcar decenas o cientos de kilómetros cuadrados.",
    "Para reconocer individuos de felinos, muchos estudios ponen dos cámaras enfrentadas en el mismo punto.",
    // --- Ungulados
    "Los pecaríes no son cerdos: forman su propia familia, <i>Tayassuidae</i>. Si el modelo sugiere «jabalí», revísalo.",
    "El pecarí de collar suele moverse en grupos: confirma cuántos se ven <b>a la vez</b>.",
    "El pecarí labiado (<i>Tayassu pecari</i>) forma manadas de decenas a cientos de animales.",
    "El pecarí de collar tiene una glándula de olor en el lomo con la que marca a su grupo.",
    "La danta (<i>Tapirus terrestris</i>) dispersa semillas a grandes distancias: la llaman la jardinera del bosque.",
    "La danta de montaña (<i>Tapirus pinchaque</i>) vive en los Andes y está en peligro.",
    "La gestación de una danta dura más de un año: cerca de 13 meses.",
    "Los venados soche (<i>Mazama</i>) son pequeños y tímidos; en foto es difícil separar sus especies.",
    // --- Roedores
    "El chigüiro (capibara) es el roedor más grande del mundo.",
    "El chigüiro puede quedarse varios minutos bajo el agua para esconderse.",
    "El ñeque o guatín (<i>Dasyprocta</i>) entierra semillas y olvida algunas: así ayuda a renovar el bosque.",
    "La guagua o lapa (<i>Cuniculus paca</i>) es nocturna: casi siempre aparece en las fotos infrarrojas.",
    "El puercoespín arborícola (<i>Coendou</i>) usa la cola prensil para sostenerse en las ramas.",
    "Si SpeciesNet sugiere una especie de otro continente, como la ardilla gris del este, corrígela por la especie local.",
    "La ardilla colorada (<i>Notosciurus granatensis</i>) es la ardilla más común en buena parte de Colombia.",
    // --- Xenartros
    "El armadillo de nueve bandas suele tener cuatro crías idénticas en cada camada.",
    "El oso hormiguero gigante tiene una lengua de unos 60 cm.",
    "El oso melero (<i>Tamandua</i>) tiene cola prensil y trepa con facilidad.",
    "Los perezosos de tres dedos bajan al suelo más o menos una vez por semana para defecar.",
    // --- Carnívoros
    "El oso de anteojos es el único oso de Suramérica.",
    "El perro venadero (<i>Speothos venaticus</i>) caza en grupo y nada bien; es muy difícil de fotografiar.",
    "El zorro perruno (<i>Cerdocyon thous</i>) es común y omnívoro; en fotos nocturnas puede confundirse con un perro.",
    "La nutria neotropical marca su territorio con heces sobre rocas cerca del agua.",
    "La nutria gigante (<i>Pteronura brasiliensis</i>) vive en familias y está en peligro.",
    "La taira o ulamá (<i>Eira barbara</i>) es un mustélido activo de día que trepa y come fruta y miel.",
    "En el cusumbo (<i>Nasua nasua</i>) las hembras andan en grupos con las crías y los machos adultos van solos.",
    "El perro de monte o kinkajú (<i>Potos flavus</i>) no es un perro: es un pariente del cusumbo con cola prensil que come fruta y néctar.",
    "El mapache cangrejero (<i>Procyon cancrivorus</i>) busca cangrejos y otros animales en las orillas.",
    // --- Otros mamíferos
    "La zarigüeya es un marsupial: sus crías terminan de desarrollarse en la bolsa de la madre.",
    "Las zarigüeyas toleran el veneno de algunas serpientes.",
    "Los micos de noche (<i>Aotus</i>) son los únicos monos nocturnos del mundo.",
    "El aullido del mono aullador se oye a varios kilómetros.",
    // --- Aves terrestres
    "Las cámaras trampa también registran aves de suelo, como pavas, paujiles y tinamúes.",
    "En los tinamúes es el macho el que incuba los huevos.",
    "El paujil de pico azul vive en el suelo del bosque y es muy sensible a la cacería y a la deforestación.",
    // --- Fototrampeo: campo
    "Las cámaras trampa registran más en senderos y pasos de agua: los animales los usan como corredores.",
    "El sensor de la cámara (PIR) detecta calor en movimiento: por eso un animal caliente la dispara y una hoja no.",
    "Reptiles y anfibios casi no disparan la cámara: su cuerpo está a la misma temperatura que el ambiente.",
    "En días muy calurosos la cámara detecta menos, porque el animal y el entorno tienen casi la misma temperatura.",
    "Muchos disparos vacíos vienen de ramas al sol movidas por el viento o de cambios bruscos de temperatura.",
    "Orientar la cámara de norte a sur evita que el sol de la mañana o la tarde la dispare.",
    "Para mamíferos medianos se suele instalar la cámara a la altura de la rodilla, unos 30 a 50 cm del suelo.",
    "De noche la cámara ilumina con infrarrojo: por eso esas fotos salen en blanco y negro.",
    "Una bolsita de sílica gel dentro de la carcasa ayuda contra la humedad del trópico.",
    "Despeja la vegetación frente a la cámara: una hoja cerca del lente puede llenar la memoria de disparos vacíos.",
    "El modo video gasta más batería y memoria que el modo foto: revisa la cámara con más frecuencia.",
    "Anota las coordenadas y la fecha de instalación de cada cámara: sin ellas los registros pierden valor.",
    "Verifica la fecha y hora de la cámara al instalarla: un reloj desfasado arruina el análisis de actividad.",
    "Muchos estudios evitan el cebo para no cambiar el comportamiento de los animales.",
    "Un video vacío también es un dato: confirma que la cámara funcionó ese día.",
    "Probar la cámara pasando frente a ella antes de irse evita perder semanas de datos.",
    "La lluvia y la neblina pueden disparar la cámara o dejar fotos borrosas.",
    // --- Fototrampeo: análisis
    "Para contar eventos independientes se suele dejar 30 a 60 minutos entre registros de la misma especie.",
    "El esfuerzo de muestreo se mide en días-cámara: número de cámaras por días que estuvieron activas.",
    "El índice de abundancia relativa suele expresarse como registros independientes por cada 100 días-cámara.",
    "Los modelos de ocupación tienen en cuenta que una especie puede estar presente y no aparecer en la cámara.",
    "Con la hora de cada registro se puede saber si una especie es diurna, nocturna o crepuscular.",
    "Contar el máximo de animales vistos a la vez da el número mínimo seguro de individuos.",
    "Varias fotos de la misma especie en la misma cámara con pocos minutos de diferencia suelen ser un solo evento.",
    "Los registros de perros, ganado o personas también importan: muestran presión sobre el hábitat.",
    "Muchas especies tienen varios nombres comunes según la región: el nombre científico evita confusiones.",
    "El ñeque, el guatín y el agutí pueden ser el mismo animal con distinto nombre según la región.",
    // --- MegaDetector y SpeciesNet
    "MegaDetector no identifica especies: solo separa animales, personas y vehículos de los cuadros vacíos.",
    "Los animales pequeños, lejanos o de noche son los más difíciles para MegaDetector: revisa también «Sin animales».",
    "Bajar la sensibilidad de MegaDetector encuentra más animales, pero también más hojas y sombras.",
    "SpeciesNet fue entrenado con decenas de millones de fotos de cámaras trampa de todo el mundo.",
    "SpeciesNet reconoce más de 2.000 categorías, entre especies, géneros, familias y otros grupos.",
    "La geocerca del país hace que SpeciesNet descarte especies que no viven donde está la cámara.",
    "Si ninguna especie supera el umbral, crAIX sube a género, familia u orden en vez de inventar una especie.",
    "Un umbral de confianza más alto da menos especies, pero más seguras.",
    "La identificación automática no reemplaza tu verificación: tú tienes la última palabra.",
    "La plataforma Wildlife Insights usa SpeciesNet para clasificar fotos de cámaras trampa.",
    // --- Uso de crAIX
    "Atajos de Revisar: <b>←/→</b> cambian de archivo, <b>A</b> aprueba, <b>M</b> mueve y <b>Ctrl+Z</b> deshace.",
    "<b>Ctrl+Y</b> rehace lo que deshiciste con <b>Ctrl+Z</b>.",
    "En Identificar especies, <b>A</b> acepta la predicción y las flechas pasan al siguiente recorte.",
    "Si todos los individuos de un video son de la misma especie, usa «Aplicar a los N individuos».",
    "Si el modelo contó de más, quita el individuo repetido con la <b>✕</b>; se puede deshacer.",
    "Cada decisión queda en la trazabilidad con el revisor, la fecha y la hora.",
    "Las tablas se ven aquí mismo; solo se descargan en Excel o CSV si lo pides.",
    "En el Resumen puedes corregir una especie sin volver a la etapa anterior.",
    "crAIX recuerda en qué archivo ibas: puedes cerrar y seguir después.",
    "Si una persona aparece en las fotos, trata esas imágenes con cuidado: son datos personales.",
  ];

  // Bolsa barajada: no repite hasta haber mostrado todos.
  let bag = [];
  function nextTip() {
    if (!bag.length) {
      bag = TIPS.map((_, i) => i);
      for (let i = bag.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [bag[i], bag[j]] = [bag[j], bag[i]];
      }
    }
    return TIPS[bag.pop()];
  }
  window.CRAIX_TIPS = TIPS;
  window.nextTip = nextTip;

  // Rota el dato de las portadas visibles cada 25 s, con un fundido suave.
  setInterval(() => {
    document.querySelectorAll(".hero-tip").forEach((p) => {
      if (!p.offsetParent || p.matches(":hover")) return;
      p.classList.add("fade");
      setTimeout(() => {
        p.innerHTML = `<b>¿Sabías que…?</b> ${nextTip()}`;
        p.classList.remove("fade");
      }, 350);
    });
  }, 25000);
})();
