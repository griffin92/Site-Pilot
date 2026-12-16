"""The guided tutorial, in English and Spanish, fitted to who is taking it.

A welcome pop-up asks five things: language, role, where the program will mostly be
used, what kind of drawings the job has, and what the person wants out of it
first. From the answers it lays out a set of short lessons:
the ones that role lives in come first, the ones they named come before
those, and the rest are still there at the end for anyone curious.

A lesson is a card at the top of the page: why it matters, a few numbered
steps, and a button that goes to the tab where the steps happen, so the
person does the thing on their own project rather than reading about it.

The program's buttons are in English, so both languages show button names
exactly as they appear on screen. There is no AI here and nothing is stored
about the person: the answers live in the browser session and are gone when
it ends. Any lesson can be opened from the list, so nothing is lost by that.
"""
import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_plan as plans

LANGS = {"en": "English", "es": "Español"}

ROLES = {"contractor": {"en": "Contractor / owner", "es": "Contratista / dueño"},
         "super": {"en": "Superintendent", "es": "Superintendente"},
         "pm": {"en": "Project manager", "es": "Gerente de proyecto"},
         "other": {"en": "A bit of everything", "es": "Un poco de todo"}}
DEVICES = {"computer": {"en": "Computer", "es": "Computadora"},
           "tablet": {"en": "Tablet", "es": "Tableta"},
           "phone": {"en": "Phone", "es": "Teléfono"}}
SETS = {"full": {"en": "A full drawing set", "es": "Un juego completo de planos"},
        "partial": {"en": "Renderings or partial plans", "es": "Renders o planos parciales"}}
GOALS = {"track": {"en": "See progress on the drawings", "es": "Ver el avance sobre los planos"},
         "subs": {"en": "Keep subs moving: emails, punch list", "es": "Mantener a los subcontratistas al día: correos, lista de pendientes"},
         "paper": {"en": "Paperwork: RFIs, submittals, daily reports", "es": "Papeleo: RFIs, submittals, reportes diarios"},
         "check": {"en": "Catch problems in the drawings early", "es": "Detectar problemas en los planos a tiempo"},
         "money": {"en": "Takeoffs, estimates and the schedule", "es": "Cuantificaciones, presupuestos y el programa de obra"}}

# Words on the tutorial's own controls.
T = {
    "pick_lang": {"en": "Language", "es": "Idioma"},
    "welcome": {"en": "A few quick questions and the tutorial is fitted to how you'll use Site Pilot. It takes about ten minutes, and you can stop and come back from the **Tutorial** button at any time.",
                "es": "Unas preguntas rápidas y el tutorial se ajusta a cómo vas a usar Site Pilot. Toma unos diez minutos, y puedes detenerte y volver cuando quieras con el botón **Tutorial**."},
    "english_ui": {"en": "", "es": "Los botones del programa están en inglés. En las lecciones aparecen en **negritas**, tal como se ven en pantalla."},
    "q_role": {"en": "What is your role?", "es": "¿Cuál es tu puesto?"},
    "q_device": {"en": "Where will you use it most?", "es": "¿Dónde lo vas a usar más?"},
    "q_set": {"en": "What does this job have to work from?", "es": "¿Con qué cuenta esta obra para trabajar?"},
    "q_goals": {"en": "What do you want out of it first? Tap any that apply, or none.",
                "es": "¿Qué quieres lograr primero? Toca los que apliquen, o ninguno."},
    "start": {"en": "Start the tutorial", "es": "Comenzar el tutorial"},
    "later": {"en": "Not now", "es": "Ahora no"},
    "no_auto": {"en": "Don't show this when the program opens", "es": "No mostrar esto al abrir el programa"},
    "lesson": {"en": "Lesson", "es": "Lección"},
    "of": {"en": "of", "es": "de"},
    "extra": {"en": "extra", "es": "extra"},
    "why": {"en": "Why", "es": "Para qué"},
    "tip": {"en": "Tip", "es": "Consejo"},
    "for_you": {"en": "For you", "es": "Para ti"},
    "back": {"en": "Back", "es": "Atrás"},
    "next": {"en": "Done, next", "es": "Listo, siguiente"},
    "finish": {"en": "Finish", "es": "Terminar"},
    "go": {"en": "Take me to", "es": "Llévame a"},
    "close": {"en": "Close tutorial", "es": "Cerrar tutorial"},
    "jump": {"en": "Go to a lesson", "es": "Ir a una lección"},
    "need_project": {"en": "This one needs a project with its drawings loaded. Do lesson 1 first.",
                     "es": "Esta necesita un proyecto con sus planos cargados. Haz primero la lección 1."},
    "side_panel": {"en": "This one is in the panel on the left side of the screen.",
                   "es": "Esta está en el panel del lado izquierdo de la pantalla."},
    "done_title": {"en": "That's the tutorial.", "es": "Ese es el tutorial."},
    "done_body": {"en": "Every lesson stays available from the **Tutorial** button. The fastest way to learn the rest is to run one real day of your job through it.",
                  "es": "Todas las lecciones siguen disponibles con el botón **Tutorial**. La forma más rápida de aprender el resto es pasar un día real de tu obra por el programa."},
    "again": {"en": "Start over with different answers", "es": "Empezar de nuevo con otras respuestas"},
    "button": {"en": "Tutorial", "es": "Tutorial"},
}

# tab: the main tab the steps happen on (None = not on a tab). side: it lives
# in the AI panel at the left. Each text is {"en": ..., "es": ...}.
LESSONS = {
    "start": {
        "tab": None,
        "title": {"en": "Start a project and load the drawings", "es": "Crea un proyecto y carga los planos"},
        "why": {"en": "Everything else hangs off a project and its drawing set.",
                "es": "Todo lo demás depende de un proyecto y de su juego de planos."},
        "steps": {"en": ["On the opening page, type the job's name under **New Project** and click **Create**.",
                         "Under **Load Drawings**, upload the set as one PDF. The limit is 200 MB; if yours is bigger, open **If the drawing set is too big to upload** under these steps.",
                         "The program reads the sheet numbers out of the drawings as the set opens and names the sheets by itself. It only has to do this once per set. If some sheets could not be read that way (a scanned set, usually), a **Sheet Indexer** box at the top of the page says which and what to do.",
                         "If a sheet comes in without a name, open **Name sheets manually** and type it.",
                         "To swap in a newer set later, use **Settings**, then **Drawings**. Once its sheets are named, the program offers to bring your measurements, progress, markups and pins over, sheet number for sheet number."],
                  "es": ["En la página inicial, escribe el nombre de la obra en **New Project** y haz clic en **Create**.",
                         "En **Load Drawings**, sube el juego de planos como un solo PDF. El límite es 200 MB; si el tuyo pesa más, abre **Si el juego de planos es demasiado grande para subirlo** debajo de estos pasos.",
                         "El programa lee los números de hoja en los planos al abrir el juego y nombra las hojas por sí solo. Solo se hace una vez por juego. Si algunas hojas no se pudieron leer así (casi siempre un juego escaneado), un cuadro **Sheet Indexer** arriba de la página dice cuáles y qué hacer.",
                         "Si una hoja queda sin nombre, abre **Name sheets manually** y escríbelo.",
                         "Para cambiar a un juego más reciente después, usa **Settings** y luego **Drawings**. Cuando sus hojas tengan nombre, el programa ofrece pasar tus mediciones, avance, marcas y pines, hoja por hoja según su número."]},
        # A sub-section, folded shut under the steps: only the people who hit the limit need it.
        "more": [{
            "title": {"en": "If the drawing set is too big to upload",
                      "es": "Si el juego de planos es demasiado grande para subirlo"},
            "intro": {"en": "The upload limit is 200 MB, and the program runs best with a set under about 50 MB. "
                            "A set that is far bigger than its page count suggests is usually carrying data nobody sees. "
                            "Keep the original file and do all of this on a copy.",
                      "es": "El límite para subir es 200 MB, y el programa trabaja mejor con un juego de menos de unos 50 MB. "
                            "Un juego que pesa mucho más de lo que sugiere su número de hojas casi siempre trae datos que nadie ve. "
                            "Conserva el archivo original y haz todo esto en una copia."},
            "steps": {
                "en": ["**Remove hidden editing data first.** Drawings and renderings saved from design programs such as Adobe Illustrator often carry a second, hidden copy of the artwork so the designer can reopen and edit it. It doesn't show on the page, it can be most of the file, and removing it changes nothing you can see.",
                       "In **Adobe Acrobat Pro**: **File**, **Save As Other**, **Optimized PDF**. In the list on the left open **Discard User Data**, tick **Discard private data of other applications**, click OK and save under a new name. Menu names vary a little between versions.",
                       "In **Bluebeam Revu**: **Document**, **Reduce File Size**. Choose **Custom Preset**, click **Edit**, and under **Miscellaneous** tick **Drop Private Data**. Click OK and run it.",
                       "**Still too big? Shrink the pictures.** In the same Acrobat window open **Images** and downsample to 150 ppi, JPEG, medium quality. In Bluebeam, move the **Quality/Compression** slider to the right. Drawings stay sharp on screen at that setting.",
                       "Acrobat's plain **Reduced Size PDF** usually does very little for this kind of file, and the free Acrobat Reader can't shrink a PDF at all.",
                       "No Acrobat Pro or Bluebeam? Ask whoever made the drawings to export them again for on-screen viewing, without editing data. In Illustrator that means saving with **Preserve Illustrator Editing Capabilities** unticked.",
                       "The smaller copy can no longer be reopened for editing in the design program. That is what the original is for."],
                "es": ["**Primero quita los datos de edición ocultos.** Los planos y renders guardados desde programas de diseño como Adobe Illustrator suelen traer una segunda copia oculta del dibujo para que el diseñador pueda volver a abrirlo y editarlo. No se ve en la hoja, puede ser la mayor parte del archivo, y quitarla no cambia nada de lo que ves.",
                       "En **Adobe Acrobat Pro**: **File**, **Save As Other**, **Optimized PDF**. En la lista de la izquierda abre **Discard User Data**, marca **Discard private data of other applications**, haz clic en OK y guarda con otro nombre. Los nombres de los menús cambian un poco según la versión (en Acrobat en español: Archivo, Guardar como otro, PDF optimizado).",
                       "En **Bluebeam Revu**: **Document**, **Reduce File Size**. Elige **Custom Preset**, haz clic en **Edit** y, en **Miscellaneous**, marca **Drop Private Data**. Haz clic en OK y ejecútalo.",
                       "**¿Sigue muy grande? Reduce las imágenes.** En la misma ventana de Acrobat abre **Images** y reduce a 150 ppi, JPEG, calidad media. En Bluebeam, mueve el control **Quality/Compression** hacia la derecha. Con ese ajuste los planos se siguen viendo nítidos en pantalla.",
                       "La opción sencilla **Reduced Size PDF** de Acrobat casi no ayuda con este tipo de archivo, y el Acrobat Reader gratuito no puede reducir un PDF.",
                       "¿No tienes Acrobat Pro ni Bluebeam? Pídele a quien hizo los planos que los exporte de nuevo para verlos en pantalla, sin datos de edición. En Illustrator eso es guardar con **Preserve Illustrator Editing Capabilities** desmarcado.",
                       "La copia reducida ya no se puede volver a abrir para editar en el programa de diseño. Para eso es el original."]},
        }],
        "set": {"partial": {"en": "Renderings have no title blocks, so the pages will come in with plain page names. Everything that doesn't read the drawings still works.",
                            "es": "Los renders no tienen cuadro de título, así que las páginas quedan con nombres genéricos. Todo lo que no depende de leer los planos sigue funcionando."}},
    },
    "planroom": {
        "tab": "Plan Room",
        "title": {"en": "Find your way around the Plan Room", "es": "Muévete por el Plan Room"},
        "why": {"en": "This is where the drawings live. Most of the other tools start from a spot on a sheet.",
                "es": "Aquí viven los planos. Casi todas las demás herramientas parten de un punto en una hoja."},
        "steps": {"en": ["Pick a sheet from the list above the drawing, or step through with the arrows. The trade buttons (A, E, P...) narrow the list.",
                         "Scroll to zoom and drag to move. **Fit** shows the whole sheet again.",
                         "Blue references on a sheet are links. Click one to jump to that detail, section or sheet.",
                         "**Split** opens a second pane beside the sheet. Pick any sheet in it, or **Pop out** to put it on another screen.",
                         "To find a word, a tag or a note anywhere in the set, open **Find** in the side panel and type it. Each result opens its sheet with every place boxed.",
                         "**Full screen** gives the drawing the whole screen. Esc brings you back."],
                  "es": ["Elige una hoja en la lista arriba del plano, o avanza con las flechas. Los botones por especialidad (A, E, P...) reducen la lista.",
                         "Usa la rueda del ratón para acercar y arrastra para mover. **Fit** vuelve a mostrar la hoja completa.",
                         "Las referencias en azul son enlaces. Haz clic en una para ir a ese detalle, corte u hoja.",
                         "**Split** abre un segundo panel junto a la hoja. Elige cualquier hoja ahí, o usa **Pop out** para pasarla a otra pantalla.",
                         "Para encontrar una palabra, una etiqueta o una nota en cualquier parte del juego, abre **Find** en el panel lateral y escríbela. Cada resultado abre su hoja con todos los lugares enmarcados.",
                         "**Full screen** le da toda la pantalla al plano. Con Esc regresas."]},
        "device": {"tablet": {"en": "On a tablet, pinch to zoom and drag with one finger. Full screen is worth using every time.",
                              "es": "En tableta, pellizca para acercar y arrastra con un dedo. Vale la pena usar Full screen siempre."},
                   "phone": {"en": "On a phone the toolbar wraps onto a few rows. Turn the phone sideways for drawings.",
                             "es": "En teléfono la barra de herramientas ocupa varias filas. Gira el teléfono para ver planos."}},
    },
    "today": {
        "tab": "Today",
        "title": {"en": "Start the day on the Today page", "es": "Empieza el día en la página Today"},
        "why": {"en": "One page that says what is late or waiting on you, counted from the project's own records.",
                "es": "Una sola página que dice qué está atrasado o esperando por ti, contado de los registros del propio proyecto."},
        "steps": {"en": ["Open **Today**. Red means late or waiting on you, orange means coming up.",
                         "Each box has a button that opens the tab its numbers come from.",
                         "**As text, for the morning huddle or a message** gives the same list to read out or paste.",
                         "It fills in as you use the rest: notes with dates, inspections, submittals, punch items, RFIs."],
                  "es": ["Abre **Today**. Rojo significa atrasado o esperando por ti; naranja, que ya viene.",
                         "Cada cuadro tiene un botón que abre la pestaña de donde salen sus números.",
                         "**As text, for the morning huddle or a message** da la misma lista para leerla en la junta o pegarla en un mensaje.",
                         "Se va llenando conforme usas lo demás: notas con fecha, inspecciones, submittals, pendientes, RFIs."]},
        "role": {"contractor": {"en": "This is the page to check each morning without opening anything else.",
                                "es": "Esta es la página para revisar cada mañana sin abrir nada más."}},
    },
    "schedule": {
        "tab": "Schedule",
        "title": {"en": "Keep the schedule", "es": "Lleva el programa de obra"},
        "why": {"en": "The Today page, the look-ahead and the emails to subs all read the schedule, so it has to be the one the job is really run from.",
                "es": "La página Today, el look-ahead y los correos a los subcontratistas leen el programa, así que tiene que ser el que de verdad rige la obra."},
        "steps": {"en": ["Open **Schedule**. If you already have a schedule, open **Import a schedule** and upload it: an Excel workbook, a .csv, or a Microsoft Project XML file. If you don't, the AI can draft one from the drawings: side panel, **Plan**, **Generate Timeline**.",
                         "Correct it in the table. **Days** is working days. **After** takes the numbers of the tasks it follows, like 3, 5. A new task goes in the empty row at the bottom. Click **Save changes**.",
                         "Once a week, fill in **Actual start** and **Actual finish** for what happened, and **Days left** for work under way. Then save.",
                         "Everything not started moves out from the date you updated through. **Finish** at the top shows how far the end date has moved from the baseline.",
                         "A red dot under **Standing** means the task was due to start or finish and nobody has said whether it did.",
                         "**Download Gantt (.xlsx)** gives the bar chart to send out."],
                  "es": ["Abre **Schedule**. Si ya tienes un programa, abre **Import a schedule** y súbelo: un libro de Excel, un .csv o un archivo XML de Microsoft Project. Si no, la IA puede preparar uno a partir de los planos: panel lateral, **Plan**, **Generate Timeline**.",
                         "Corrígelo en la tabla. **Days** son días hábiles. **After** lleva los números de las tareas a las que sigue, por ejemplo 3, 5. Una tarea nueva va en el renglón vacío del final. Haz clic en **Save changes**.",
                         "Una vez por semana, llena **Actual start** y **Actual finish** con lo que pasó, y **Days left** para el trabajo en curso. Luego guarda.",
                         "Todo lo que no ha empezado se recorre a partir de la fecha hasta la que actualizaste. **Finish**, arriba, muestra cuánto se ha movido la fecha de terminación respecto a la línea base.",
                         "Un punto rojo en **Standing** significa que la tarea debía empezar o terminar y nadie ha dicho si así fue.",
                         "**Download Gantt (.xlsx)** entrega la gráfica de barras para enviarla."]},
        "role": {"super": {"en": "Pick one day a week for the update. Five minutes on Friday keeps Monday's look-ahead honest.",
                           "es": "Elige un día a la semana para actualizar. Cinco minutos el viernes mantienen confiable el look-ahead del lunes."},
                 "pm": {"en": "If the schedule lives in Microsoft Project or P6, keep it there and bring in a fresh copy whenever it changes. The current one is kept under **Earlier versions**.",
                        "es": "Si el programa vive en Microsoft Project o P6, mantenlo ahí y sube una copia nueva cada vez que cambie. El actual se conserva en **Earlier versions**."}},
    },
    "lookahead": {
        "tab": "Schedule",
        "title": {"en": "Run the look-ahead", "es": "Revisa el look-ahead"},
        "why": {"en": "It checks every activity coming up against the submittals, RFIs, inspections and blocking, so you find out what is in the way before the crew does.",
                "es": "Compara cada actividad que viene con los submittals, RFIs, inspecciones y refuerzos, para que sepas qué estorba antes que la cuadrilla."},
        "steps": {"en": ["Open **Schedule** and switch the view at the top to **Look-ahead**. Pick two, three or four weeks.",
                         "Each activity shows what is in its way. Red needs action now, orange is coming up, and green **Clear to go** means nothing on record stands in front of it.",
                         "The small grey words after each line say why it is there: the schedule, the same word in both names, or a rule such as closing up a wall.",
                         "If a line isn't really in the way, open **Correct this list** and take it off; it stays off. Add anything the records don't know about, like an owner's decision.",
                         "**Download look-ahead (PDF)** is the sheet for the weekly meeting. The Directory puts each sub's part in their email."],
                  "es": ["Abre **Schedule** y cambia la vista de arriba a **Look-ahead**. Elige dos, tres o cuatro semanas.",
                         "Cada actividad muestra qué le estorba. Rojo requiere acción ya, naranja es lo que viene, y el verde **Clear to go** significa que nada en los registros la detiene.",
                         "Las palabras grises pequeñas después de cada línea dicen por qué está ahí: el programa, la misma palabra en ambos nombres, o una regla como cerrar un muro.",
                         "Si una línea en realidad no estorba, abre **Correct this list** y quítala; no vuelve a aparecer. Agrega lo que los registros no saben, como una decisión del dueño.",
                         "**Download look-ahead (PDF)** es la hoja para la junta semanal. El Directory pone la parte de cada subcontratista en su correo."]},
        "role": {"super": {"en": "It is only as good as the logs behind it. A submittal with no lead time, or an inspection that isn't on the list, can't warn you.",
                           "es": "Vale lo que valgan los registros. Un submittal sin tiempo de entrega, o una inspección que no está en la lista, no puede avisarte."}},
    },
    "changes": {
        "tab": "Changes",
        "title": {"en": "Log changes and T&M", "es": "Registra cambios y T&M"},
        "why": {"en": "A job loses money on changes quietly: work done on a nod, a notice sent late, a price nobody chased. One line per change, from the day it is spotted, stops that.",
                "es": "Una obra pierde dinero en los cambios sin que se note: trabajo hecho de palabra, un aviso tardío, un precio que nadie persiguió. Una línea por cambio, desde el día en que se detecta, lo evita."},
        "steps": {"en": ["Open **Changes**. Under **Contract terms** enter the original contract and the number of days the contract gives you to send written notice of a change.",
                         "The day a change is spotted, add it under **Add a change**, even with no price yet. If it comes from an RFI, pick the RFI.",
                         "In the table, fill in **Price**, **Cost** and **Days** as they firm up, and move **Status** along: Priced, Submitted, Approved.",
                         "Tick **Going ahead** when the work is being done before the change is signed. The top of the page shows how much is proceeding unsigned.",
                         "**Details and paperwork** writes the change order request as a PDF to send to the owner.",
                         "For time-and-material work, switch to **T&M tickets**: who worked, the hours, the rate, the materials. Print the ticket and get it signed the same day."],
                  "es": ["Abre **Changes**. En **Contract terms** escribe el monto original del contrato y los días que el contrato te da para avisar por escrito de un cambio.",
                         "El día que se detecta un cambio, agrégalo en **Add a change**, aunque todavía no tenga precio. Si viene de un RFI, elige el RFI.",
                         "En la tabla, llena **Price**, **Cost** y **Days** conforme se definan, y avanza **Status**: Priced, Submitted, Approved.",
                         "Marca **Going ahead** cuando el trabajo se está haciendo antes de que el cambio esté firmado. Arriba se ve cuánto se está ejecutando sin firma.",
                         "**Details and paperwork** genera la solicitud de orden de cambio en PDF para enviarla al dueño.",
                         "Para trabajo por tiempo y materiales, cambia a **T&M tickets**: quién trabajó, las horas, la tarifa, los materiales. Imprime el ticket y consigue la firma el mismo día."]},
        "role": {"super": {"en": "Your part is the ticket. Write it before you leave the site and get a signature for the hours, even if the price is still being argued.",
                           "es": "Tu parte es el ticket. Escríbelo antes de salir de la obra y consigue la firma de las horas, aunque el precio todavía se esté discutiendo."},
                 "pm": {"en": "Watch two numbers at the top: **With the owner** and **Proceeding unsigned**. Those are the dollars nobody has agreed to yet.",
                        "es": "Vigila dos números de arriba: **With the owner** y **Proceeding unsigned**. Son los dólares que nadie ha aceptado todavía."}},
    },
    "measure": {
        "tab": "Plan Room",
        "title": {"en": "Measure on a sheet", "es": "Mide sobre una hoja"},
        "why": {"en": "Lengths, areas and counts straight off the drawing, kept with the sheet.",
                "es": "Longitudes, áreas y conteos directo del plano, guardados con la hoja."},
        "steps": {"en": ["Click **Set scale** and pick the sheet's scale. If it isn't printed, use the calibrate button beside it: click both ends of a dimension on the sheet and type its length.",
                         "**Length**: click the start, then the end. **Run**: click each bend, then press Enter.",
                         "**Area**: click each corner, then press Enter. **Count**: click each item, then press Enter.",
                         "**Log** lists every measurement on the sheet with totals. Click a name to rename it.",
                         "**Undo** takes back the last one."],
                  "es": ["Haz clic en **Set scale** y elige la escala de la hoja. Si no está impresa, usa el botón de calibrar que está al lado: haz clic en los dos extremos de una cota de la hoja y escribe su medida.",
                         "**Length**: clic al inicio y luego al final. **Run**: clic en cada quiebre y luego Enter.",
                         "**Area**: clic en cada esquina y luego Enter. **Count**: clic en cada elemento y luego Enter.",
                         "**Log** lista todas las medidas de la hoja con sus totales. Haz clic en un nombre para cambiarlo.",
                         "**Undo** deshace la última."]},
        "set": {"partial": {"en": "A rendering is a perspective view with no scale, so lengths and areas on it mean nothing. Counts are fine.",
                            "es": "Un render es una vista en perspectiva sin escala, así que las longitudes y áreas no significan nada. Los conteos sí sirven."}},
    },
    "markup": {
        "tab": "Plan Room",
        "title": {"en": "Mark up a sheet and send it", "es": "Anota una hoja y envíala"},
        "why": {"en": "A cloud and a few words on the actual sheet settles what a paragraph can't.",
                "es": "Una nube y unas palabras sobre la hoja aclaran lo que un párrafo no puede."},
        "steps": {"en": ["Click **Markup**. Choose **Cloud**, **Arrow** or **Note** and click on the sheet.",
                         "**Move** drags a markup, **Edit text** changes its words, **Remove** deletes it.",
                         "**Export PDF** gives you the sheet at full size with the markups on it, ready to send.",
                         "**To RFI** starts an RFI from a markup, with the note and the sheet filled in."],
                  "es": ["Haz clic en **Markup**. Elige **Cloud**, **Arrow** o **Note** y haz clic sobre la hoja.",
                         "**Move** arrastra una anotación, **Edit text** cambia su texto, **Remove** la borra.",
                         "**Export PDF** te da la hoja a tamaño real con las anotaciones, lista para enviar.",
                         "**To RFI** inicia un RFI desde una anotación, con la nota y la hoja ya llenas."]},
    },
    "track": {
        "tab": "Plan Room",
        "title": {"en": "Track progress on the drawings", "es": "Lleva el avance sobre los planos"},
        "why": {"en": "Tap things off on the sheet as they get done, and the drawing becomes the record of where the job stands.",
                "es": "Marca las cosas en la hoja conforme se terminan, y el plano se vuelve el registro de cómo va la obra."},
        "steps": {"en": ["Click **Track** and pick what you are tracking in the first list: devices, fixtures, walls, finishes and more.",
                         "**Add** places a marker. **Find look-alikes** marks every matching symbol at once: click two corners around one of them.",
                         "**Mark done** moves a marker to its next stage each time you click it. The color shows the stage.",
                         "For walls and finishes, **Add** draws along the wall or around the area.",
                         "Open the **Progress** tab for totals by stage, the pace, and **Build the report** for a PDF."],
                  "es": ["Haz clic en **Track** y elige en la primera lista qué vas a seguir: dispositivos, muebles, muros, acabados y más.",
                         "**Add** coloca un marcador. **Find look-alikes** marca de una vez todos los símbolos iguales: haz clic en dos esquinas alrededor de uno.",
                         "**Mark done** pasa un marcador a su siguiente etapa cada vez que le haces clic. El color indica la etapa.",
                         "En muros y acabados, **Add** dibuja a lo largo del muro o alrededor del área.",
                         "Abre la pestaña **Progress** para ver totales por etapa, el ritmo, y **Build the report** para un PDF."]},
        "role": {"contractor": {"en": "You don't have to place the markers yourself. The Progress tab and its report are where you read what the field marked.",
                                "es": "No tienes que poner los marcadores tú. En la pestaña Progress y su reporte lees lo que marcó el personal de campo."},
                 "pm": {"en": "The Progress report is the page to send an owner: counts by stage, pace and a projected finish.",
                        "es": "El reporte de Progress es la página para enviarle al cliente: cantidades por etapa, ritmo y fecha estimada de término."}},
        "device": {"tablet": {"en": "This is the tool a tablet is best at: walk the floor and tap things off as you see them.",
                              "es": "Para esto es ideal la tableta: recorre la obra y marca lo que vas viendo."}},
        "set": {"partial": {"en": "On renderings you can still place markers by hand. Find look-alikes and the footage totals need real plans.",
                            "es": "En renders puedes colocar marcadores a mano. Find look-alikes y los totales de medidas necesitan planos reales."}},
    },
    "punch": {
        "tab": "Punch List",
        "title": {"en": "Run the punch list", "es": "Lleva la lista de pendientes (punch list)"},
        "why": {"en": "Each item is pinned to its spot on a sheet, with who owns it and when it's due.",
                "es": "Cada pendiente queda fijado en su lugar en la hoja, con quién es responsable y para cuándo."},
        "steps": {"en": ["In the **Plan Room**, click **Pin**, click the exact spot, and leave it as a punch item. Describe the item, who is responsible and the date.",
                         "Or add one from the **Punch List** tab with **Add item**.",
                         "An item goes **Open**, then **Ready for review** when the sub says it's done, then **Closed** after you walk it.",
                         "Add a photo as found and another as corrected.",
                         "Download the list as a PDF or a CSV."],
                  "es": ["En **Plan Room**, haz clic en **Pin**, luego en el punto exacto, y déjalo como pendiente (Punch item). Describe el pendiente, quién es responsable y la fecha.",
                         "O agrégalo desde la pestaña **Punch List** con **Add item**.",
                         "Un pendiente pasa de **Open** a **Ready for review** cuando el subcontratista avisa que terminó, y a **Closed** cuando lo revisas en sitio.",
                         "Agrega una foto de cómo se encontró y otra de cómo quedó.",
                         "Descarga la lista en PDF o en CSV."]},
    },
    "inspect": {
        "tab": "Inspections",
        "title": {"en": "Keep the inspections straight", "es": "Controla las inspecciones"},
        "why": {"en": "A missed inspection stops the trade behind it. This keeps the list, the dates and the results in one place.",
                "es": "Una inspección que se pasa detiene a la especialidad que sigue. Aquí están la lista, las fechas y los resultados en un solo lugar."},
        "steps": {"en": ["Open **Inspections** and click **Add the usual list for a restaurant build-out**, or add your own.",
                         "Give each one a date and a time window when it's scheduled. Today shows the ones coming.",
                         "Record the result. A pass offers to move the matching tracked items to Inspected.",
                         "A failed inspection offers a re-inspection line so it isn't forgotten.",
                         "When you mark a wall closed in on the drawings, the program checks what is behind it first."],
                  "es": ["Abre **Inspections** y haz clic en **Add the usual list for a restaurant build-out**, o agrega las tuyas.",
                         "Ponle fecha y horario a cada una cuando esté programada. Today muestra las que vienen.",
                         "Registra el resultado. Si pasa, ofrece mover los elementos relacionados a Inspected.",
                         "Si no pasa, ofrece una línea de reinspección para que no se olvide.",
                         "Cuando marcas un muro como cerrado en los planos, el programa revisa primero lo que hay detrás."]},
    },
    "daily": {
        "tab": "Daily Report",
        "title": {"en": "Write the daily report", "es": "Escribe el reporte diario"},
        "why": {"en": "Five minutes at the end of the day, and it is the record you'll want in a dispute.",
                "es": "Cinco minutos al final del día, y es el registro que vas a querer si hay una disputa."},
        "steps": {"en": ["Open **Daily Report** and pick the date.",
                         "**Get weather** fills in the day's conditions for the jobsite.",
                         "Type the work done, or use **Talk it instead of typing** and file the recording.",
                         "**Tidy wording with AI** cleans up your notes without adding anything.",
                         "**Save report**, then **Download PDF**. Progress you marked on the drawings can be added as lines."],
                  "es": ["Abre **Daily Report** y elige la fecha.",
                         "**Get weather** llena las condiciones del día para la obra.",
                         "Escribe el trabajo realizado, o usa **Talk it instead of typing** y guarda la grabación.",
                         "**Tidy wording with AI** ordena tus notas sin agregar nada.",
                         "**Save report** y luego **Download PDF**. El avance que marcaste en los planos se puede agregar como renglones."]},
        "role": {"pm": {"en": "You'll mostly read these. Today flags a workday with no report on file.",
                        "es": "Tú sobre todo los vas a leer. Today avisa si un día hábil quedó sin reporte."}},
        "device": {"phone": {"en": "Talking the report into a phone from the truck is the quickest way to get it done.",
                             "es": "Dictar el reporte en el teléfono desde la camioneta es la forma más rápida de terminarlo."}},
    },
    "submittals": {
        "tab": "Submittals",
        "title": {"en": "Submittals and long-lead items", "es": "Submittals y materiales de entrega tardada"},
        "why": {"en": "It works out the last day to order each item, and tells you when one is late.",
                "es": "Calcula el último día para pedir cada material y te avisa cuando uno va tarde."},
        "steps": {"en": ["Open **Submittals** and click **Add the usual long-lead items for a restaurant build-out**, or add your own.",
                         "Give a line its lead time in weeks and the date it's needed on site. **Order by** is worked out from those.",
                         "Fill in the dates as things happen: sent, back, ordered, expected, delivered.",
                         "**Standing** says in plain words where each line is. Red needs you now.",
                         "The seeded lead times are typical. Replace them with your supplier's quote."],
                  "es": ["Abre **Submittals** y haz clic en **Add the usual long-lead items for a restaurant build-out**, o agrega los tuyos.",
                         "Ponle a cada renglón su tiempo de entrega en semanas y la fecha en que se necesita en obra. **Order by** se calcula con eso.",
                         "Llena las fechas conforme pasan las cosas: enviado, devuelto, pedido, esperado, entregado.",
                         "**Standing** dice en palabras sencillas cómo va cada renglón. Rojo te necesita ya.",
                         "Los tiempos de entrega precargados son típicos. Cámbialos por la cotización de tu proveedor."]},
    },
    "rfi": {
        "tab": "RFIs",
        "title": {"en": "Write and track RFIs", "es": "Escribe y da seguimiento a los RFIs"},
        "why": {"en": "Say the problem the way you'd say it out loud; the program writes it up and keeps the log.",
                "es": "Di el problema como lo dirías en voz alta; el programa lo redacta y lleva el registro."},
        "steps": {"en": ["Open **RFIs**. Describe the issue in your own words and pick the sheets it refers to.",
                         "Click **Draft RFI**. Read the draft and correct it: it is yours, not the AI's.",
                         "**Issue** it and download the PDF to send.",
                         "When the answer comes back, open the RFI's **Update** section and record it.",
                         "The log shows days out, and Today flags the late ones."],
                  "es": ["Abre **RFIs**. Describe el problema con tus palabras y elige las hojas a las que se refiere.",
                         "Haz clic en **Draft RFI**. Lee el borrador y corrígelo: es tuyo, no de la IA.",
                         "Emítelo con **Issue** y descarga el PDF para enviarlo.",
                         "Cuando llegue la respuesta, abre la sección **Update** del RFI y regístrala.",
                         "El registro muestra los días que lleva abierto, y Today marca los atrasados."]},
    },
    "directory": {
        "tab": "Directory",
        "title": {"en": "The directory and email drafts", "es": "El directorio y los borradores de correo"},
        "why": {"en": "The weekly emails to subs, written from the project's records instead of from memory.",
                "es": "Los correos semanales a los subcontratistas, escritos con los registros del proyecto y no de memoria."},
        "steps": {"en": ["Open **Directory** and add each sub, supplier and the architect, with a trade and an email.",
                         "Under **How drafts open, and your sign-off**, enter your name and choose your mail program.",
                         "Pick who it's **To** and **What** it's about: look-ahead, inspection reminder, punch list and more.",
                         "Tick the lines that go in, fix the wording, and open it in your mail to send. The program never sends anything itself.",
                         "**Worth sending now** lists the emails the records suggest today."],
                  "es": ["Abre **Directory** y agrega a cada subcontratista, proveedor y al arquitecto, con su especialidad y correo.",
                         "En **How drafts open, and your sign-off**, escribe tu nombre y elige tu programa de correo.",
                         "Elige para quién es en **To** y de qué trata en **What**: look-ahead, recordatorio de inspección, lista de pendientes y más.",
                         "Marca los renglones que van, ajusta la redacción y ábrelo en tu correo para enviarlo. El programa nunca envía nada por sí solo.",
                         "**Worth sending now** lista los correos que los registros sugieren hoy."]},
    },
    "ai": {
        "tab": None, "side": True,
        "title": {"en": "Ask the drawings and run the audits", "es": "Pregúntale a los planos y corre las auditorías"},
        "why": {"en": "A second set of eyes on the set. It points; you decide.",
                "es": "Un segundo par de ojos sobre los planos. El programa señala; tú decides."},
        "steps": {"en": ["In the left panel, choose the scope: the current sheet, chosen sheets or the entire set.",
                         "**Ask**: type a question and click **Ask the drawings**. Answers show the spot on the sheet they came from.",
                         "**Scan**: **Clash Audit** looks for conflicts between trades, **Watch List** for things easy to overlook.",
                         "If a finding is wrong, **Dismiss** it and say why. Later audits are told what you said.",
                         "**Note** sends a finding to the Notes tab so it isn't lost."],
                  "es": ["En el panel izquierdo, elige el alcance: la hoja actual, hojas escogidas o todo el juego.",
                         "**Ask**: escribe una pregunta y haz clic en **Ask the drawings**. Las respuestas muestran el punto de la hoja de donde salieron.",
                         "**Scan**: **Clash Audit** busca conflictos entre especialidades, **Watch List** busca cosas fáciles de pasar por alto.",
                         "Si un hallazgo está mal, usa **Dismiss** y di por qué. Las siguientes auditorías toman en cuenta lo que dijiste.",
                         "**Note** envía un hallazgo a la pestaña Notes para que no se pierda."]},
        "all": {"en": "The AI can be wrong or miss things. Check what it finds against the drawings before acting on it.",
                "es": "La IA puede equivocarse u omitir cosas. Revisa contra los planos lo que encuentre antes de actuar."},
        "set": {"partial": {"en": "These tools are built for plans and specs. On renderings they have little to go on.",
                            "es": "Estas herramientas están hechas para planos y especificaciones. Con renders tienen poco de dónde partir."}},
    },
    "blocking": {
        "tab": "Blocking",
        "title": {"en": "Find the blocking before the walls close", "es": "Encuentra los refuerzos (blocking) antes de cerrar muros"},
        "why": {"en": "Blocking is rarely drawn. This reads the set for everything that will hang on a wall or ceiling.",
                "es": "El blocking casi nunca viene dibujado. Aquí se leen los planos para encontrar todo lo que irá colgado de un muro o plafón."},
        "steps": {"en": ["Open **Blocking** and scan the sheets it suggests.",
                         "Each item gets a typical height and backing. Typical is labeled typical: check it against the product.",
                         "The items show as marks on their sheets in the Plan Room.",
                         "Set each one to Installed, then Checked, before the wall is closed.",
                         "Download the blocking schedule as a PDF for the framer."],
                  "es": ["Abre **Blocking** y escanea las hojas que sugiere.",
                         "Cada elemento recibe una altura y un refuerzo típicos. Lo típico viene marcado como típico: verifícalo con el producto.",
                         "Los elementos aparecen como marcas en sus hojas en el Plan Room.",
                         "Pon cada uno en Installed y luego en Checked antes de cerrar el muro.",
                         "Descarga el programa de blocking en PDF para el instalador de bastidores."]},
    },
    "money": {
        "tab": "Estimator",
        "title": {"en": "Takeoff, estimate and schedule", "es": "Cuantificación, presupuesto y programa de obra"},
        "why": {"en": "A first pass at quantities, cost and a schedule from the drawings, for you to correct.",
                "es": "Una primera pasada de cantidades, costo y programa a partir de los planos, para que tú la corrijas."},
        "steps": {"en": ["In the left panel, **Scan**, then **Material Takeoff** lists quantities found on the sheets in scope.",
                         "Open **Estimator** and click **Seed from Takeoff**. Unit costs start at zero: yours go in.",
                         "**Save to project**, and **Download Estimate (.xlsx)** for the spreadsheet.",
                         "In the left panel, **Plan**: **Generate Timeline**, then **Build schedule from this timeline**.",
                         "**Download Gantt (.xlsx)** gives a schedule you can keep editing. **Build Look-Ahead** gives the next weeks."],
                  "es": ["En el panel izquierdo, **Scan** y luego **Material Takeoff** lista las cantidades encontradas en las hojas del alcance.",
                         "Abre **Estimator** y haz clic en **Seed from Takeoff**. Los costos unitarios empiezan en cero: van los tuyos.",
                         "**Save to project**, y **Download Estimate (.xlsx)** para la hoja de cálculo.",
                         "En el panel izquierdo, **Plan**: **Generate Timeline** y luego **Build schedule from this timeline**.",
                         "**Download Gantt (.xlsx)** te da un programa que puedes seguir editando. **Build Look-Ahead** da las próximas semanas."]},
        "all": {"en": "Treat every quantity and duration as a draft. Price and schedule from your own check of the drawings.",
                "es": "Toma cada cantidad y duración como borrador. Cotiza y programa con tu propia revisión de los planos."},
    },
    "revisions": {
        "tab": "Revisions",
        "title": {"en": "Compare a revised set", "es": "Compara un juego revisado"},
        "why": {"en": "When the architect re-issues, see what moved without flipping sheet by sheet.",
                "es": "Cuando el arquitecto reemite planos, ve qué cambió sin revisar hoja por hoja."},
        "steps": {"en": ["Open **Revisions** and upload the re-issued set.",
                         "Click **Compare**. Sheets are paired by number and the changes are outlined.",
                         "**Send to notes** keeps a change on your list.",
                         "Download the change list as a PDF.",
                         "When you're ready to work from the new set, switch to it in **Settings**, **Drawings**."],
                  "es": ["Abre **Revisions** y sube el juego reemitido.",
                         "Haz clic en **Compare**. Las hojas se emparejan por número y los cambios quedan señalados.",
                         "**Send to notes** guarda un cambio en tu lista.",
                         "Descarga la lista de cambios en PDF.",
                         "Cuando vayas a trabajar con el juego nuevo, cámbialo en **Settings**, **Drawings**."]},
    },
    "closeout": {
        "tab": "Closeout",
        "title": {"en": "Close the job out", "es": "Cierra la obra"},
        "why": {"en": "Manuals, warranties and as-builts are easiest to collect before the subs leave.",
                "es": "Los manuales, garantías y planos as-built se juntan más fácil antes de que se vayan los subcontratistas."},
        "steps": {"en": ["Open **Closeout** and click **Add the usual closeout list for a restaurant build-out**.",
                         "Say who each item comes from and when it's due.",
                         "Move each one from Requested to Received to Turned over.",
                         "The Directory can draft the email asking each sub for what they still owe."],
                  "es": ["Abre **Closeout** y haz clic en **Add the usual closeout list for a restaurant build-out**.",
                         "Indica de quién viene cada documento y para cuándo.",
                         "Pasa cada uno de Requested a Received y a Turned over.",
                         "El Directory puede redactar el correo pidiéndole a cada subcontratista lo que aún debe."]},
    },
    "schedcheck": {
        "tab": "Schedule",
        "title": {"en": "Check the schedule's order and tighten it", "es": "Revisa el orden del programa y ajústalo"},
        "why": {"en": "A schedule can add up and still be wrong: trim before drywall, grading held behind paint. The program reads the order the way a builder would and says what to fix, what to check and what is missing.",
                "es": "Un programa puede cuadrar y aun así estar mal: molduras antes del drywall, nivelación detenida detrás de la pintura. El programa lee el orden como lo haría un constructor y dice qué corregir, qué revisar y qué falta."},
        "steps": {"en": ["Open **Schedule** and then **Sequence check**. Red **Fix** is an order that cannot be built. Orange **Check** is worth a look. Blue **Missing** is work the drawings or the job call for that has no line.",
                         "Where lines wait on work they do not depend on, **Re-link them** lets inside and outside work run side by side. The new finish date is shown before anything changes.",
                         "For a check you have settled, press **Looked into it** and it is put away.",
                         "**Add a line** puts one task where it belongs. Type it in a sentence and press **Fill in**, or choose what it follows and what waits for it. The dates and the new finish show before you add it.",
                         "In **After**, 12 means after line 12 finishes. 12SS starts when line 12 starts, 12SS+3 three working days into it, and 12+2 waits two working days after it finishes.",
                         "**Slack** is how many working days a line can slip before the finish moves. Zero means that line is driving the job.",
                         "**Durations from quantities** works the days out from square feet and counts, at rates you can change to match your crews."],
                  "es": ["Abre **Schedule** y luego **Sequence check**. **Fix** en rojo es un orden que no se puede construir. **Check** en naranja merece una revisión. **Missing** en azul es trabajo que piden los planos o la obra y no tiene renglón.",
                         "Donde hay renglones esperando trabajo del que no dependen, **Re-link them** deja que el trabajo interior y exterior corran a la par. La nueva fecha de terminación se muestra antes de cambiar nada.",
                         "Para una revisión que ya resolviste, presiona **Looked into it** y se guarda.",
                         "**Add a line** pone una tarea donde corresponde. Escríbela en una frase y presiona **Fill in**, o elige a qué sigue y qué la espera. Las fechas y la nueva terminación aparecen antes de agregarla.",
                         "En **After**, 12 significa después de que termine el renglón 12. 12SS empieza cuando empieza el 12, 12SS+3 tres días hábiles después de su inicio, y 12+2 espera dos días hábiles después de que termine.",
                         "**Slack** es cuántos días hábiles puede atrasarse un renglón antes de mover la terminación. Cero significa que ese renglón rige la obra.",
                         "**Durations from quantities** calcula los días a partir de pies cuadrados y conteos, con rendimientos que puedes cambiar según tus cuadrillas."]},
        "role": {"super": {"en": "Before the AI drafts a schedule, answer **What the drawings can't tell it** in the AI panel: who lives there, where trucks get in, which subs have given dates. With someone living in the house, the check also asks for dust walls, floor protection and agreed outage days.",
                           "es": "Antes de que la IA prepare un programa, contesta **What the drawings can't tell it** en el panel de IA: quién vive ahí, por dónde entran los camiones, qué subcontratistas ya dieron fechas. Si hay gente viviendo en la casa, la revisión también pide muros contra polvo, protección de pisos y días de corte acordados."}},
    },
    "sets": {
        "tab": "Plan Room",
        "title": {"en": "Several drawing files, and sheets with no text", "es": "Varios archivos de planos, y hojas sin texto"},
        "why": {"en": "Architectural and structural often arrive as separate files, and some engineers' sheets are drawn so their lettering is not text. Both are handled, so a marker on one sheet still opens the sheet it points at.",
                "es": "Los planos arquitectónicos y estructurales suelen llegar en archivos separados, y las hojas de algunos ingenieros se dibujan de modo que sus letras no son texto. Ambos casos se manejan, para que un marcador en una hoja siga abriendo la hoja a la que apunta."},
        "steps": {"en": ["When you load drawings, choose all the files together. With more than one, set the order under **Order to join them in** and press **Join 2 files and open** (the number is however many you chose).",
                         "They become one set. A section marker on the architect's plan opens the engineer's detail sheet, and the AI reads all of it for the schedule.",
                         "To change sets later: **Settings**, **Drawings**, **Switch to a different set**. Measurements and markups are offered back, sheet number for sheet number.",
                         "A sheet whose lettering is drawn as shapes is read as a picture, once, when the set opens. It takes ten to twenty seconds a sheet and then its markers link like the rest.",
                         "Reading from a picture is not exact. A marker it could not make out is simply not a link, and a sheet name it got wrong is put right under **Settings**, **Drawings**."],
                  "es": ["Al cargar planos, elige todos los archivos juntos. Con más de uno, define el orden en **Order to join them in** y presiona **Join 2 files and open** (el número es la cantidad que elegiste).",
                         "Se vuelven un solo juego. Un marcador de sección en la planta del arquitecto abre la hoja de detalles del ingeniero, y la IA lee todo para el programa.",
                         "Para cambiar de juego después: **Settings**, **Drawings**, **Switch to a different set**. Las medidas y anotaciones se ofrecen de vuelta, hoja por hoja según su número.",
                         "Una hoja cuyas letras están dibujadas como figuras se lee como imagen, una sola vez, al abrir el juego. Toma de diez a veinte segundos por hoja y después sus marcadores enlazan como los demás.",
                         "Leer de una imagen no es exacto. Un marcador que no se pudo distinguir simplemente no es enlace, y un nombre de hoja mal leído se corrige en **Settings**, **Drawings**."]},
    },
    "keeping": {
        "tab": None,
        "title": {"en": "Staying signed in, and the weekly backup", "es": "Mantener la sesión, y el respaldo semanal"},
        "why": {"en": "A refresh on a phone should not send you back to the password, and a year of job records should not depend on nobody making a mistake.",
                "es": "Refrescar la página en el teléfono no debería regresarte a la contraseña, y un año de registros de obra no debería depender de que nadie se equivoque."},
        "steps": {"en": ["Once you sign in, this browser stays signed in through a refresh, and comes back to the project you had open. It ends after 12 hours without use, or 30 days.",
                         "On a shared or borrowed device, sign out when you are done. That takes the browser's pass back.",
                         "The database is copied once a week on its own: schedules, reports, RFIs, lists and measurements. The last eight copies are kept.",
                         "Under **Settings**, **People**, **Backups of the database**, press **Make a backup now** before anything risky, such as a large import.",
                         "Now and then, press **Get it ready to download** and keep the file somewhere other than this account. Drawings, photos and video are files and are not in it."],
                  "es": ["Una vez que inicias sesión, este navegador la mantiene al refrescar y regresa al proyecto que tenías abierto. Termina tras 12 horas sin uso, o a los 30 días.",
                         "En un dispositivo compartido o prestado, cierra la sesión al terminar. Eso retira el pase del navegador.",
                         "La base de datos se copia sola una vez por semana: programas, reportes, RFIs, listas y medidas. Se conservan las últimas ocho copias.",
                         "En **Settings**, **People**, **Backups of the database**, presiona **Make a backup now** antes de algo riesgoso, como una importación grande.",
                         "De vez en cuando, presiona **Get it ready to download** y guarda el archivo en otro lugar que no sea esta cuenta. Los planos, fotos y video son archivos y no van incluidos."]},
    },
    "precon": {
        "tab": "Review",
        "title": {"en": "Before the job starts: review, logistics and the checklist", "es": "Antes de empezar la obra: revisión, logística y lista"},
        "why": {"en": "What you learn reading the drawings is lost unless it is written down where the sheet is. These pages keep it: how far through the set you are, what you asked, what the drawings say, where everything goes on the lot, and what must be true before the first truck arrives.",
                "es": "Lo que aprendes al leer los planos se pierde si no queda escrito junto a la hoja. Estas páginas lo guardan: cuánto llevas del juego, qué preguntaste, qué dicen los planos, dónde va cada cosa en el lote y qué debe cumplirse antes de que llegue el primer camión."},
        "steps": {"en": ["In the **Plan Room**, under the drawing, set **Review of this sheet** as you read, and type any question in the box beside it. **Review** (in Drawings) shows the whole set and every question.",
                         "To pin a question to a spot, choose **Pin** in the toolbar, click the spot, and choose **Question about the drawings**.",
                         "On **Review**, **Questions** has a **Meeting agenda** to download, and each question can **Start an RFI**.",
                         "**Facts** keeps what the set says, with the sheet it came from. What the AI reads waits unconfirmed until you tick it. **Schedules** lifts the door, window and finish schedules into tables.",
                         "**Conflicts** lists sheets the set points at and does not contain, and where sheets disagree. Treat each as a lead: open the sheets and look.",
                         "For the site plan: **Pin**, click the spot, choose **Site logistics**, then what goes there. A fence or truck route is placed corner by corner. **Logistics** (in Site) draws the plan for each phase and makes a PDF.",
                         "**Photo Walk** has a walk called **Before work starts**: the street, the neighbors' fences, the house as it stands. Do it before anything is touched.",
                         "**Precon** (in Office) holds the checklist, the buyout by trade, and the **Job brief**: the job on one page, built from all of the above."],
                  "es": ["En **Plan Room**, bajo el plano, marca **Review of this sheet** conforme lees, y escribe cualquier pregunta en el cuadro de al lado. **Review** (en Drawings) muestra todo el juego y cada pregunta.",
                         "Para fijar una pregunta en un punto, elige **Pin** en la barra, haz clic en el punto y elige **Question about the drawings**.",
                         "En **Review**, **Questions** tiene una **Meeting agenda** para descargar, y cada pregunta puede **Start an RFI**.",
                         "**Facts** guarda lo que dice el juego, con la hoja de donde salió. Lo que lee la IA queda sin confirmar hasta que lo marques. **Schedules** pasa las tablas de puertas, ventanas y acabados a tablas.",
                         "**Conflicts** enumera hojas a las que el juego apunta y no contiene, y dónde las hojas no coinciden. Trata cada una como una pista: abre las hojas y revisa.",
                         "Para el plano de sitio: **Pin**, clic en el punto, elige **Site logistics** y luego qué va ahí. Una cerca o ruta de camiones se coloca esquina por esquina. **Logistics** (en Site) dibuja el plan de cada fase y genera un PDF.",
                         "**Photo Walk** tiene un recorrido llamado **Before work starts**: la calle, las cercas de los vecinos, la casa como está. Hazlo antes de tocar nada.",
                         "**Precon** (en Office) contiene la lista, las contrataciones por oficio y el **Job brief**: la obra en una página, armada con todo lo anterior."]},
    },
    "signs": {
        "tab": "Signs",
        "title": {"en": "A sign in every room", "es": "Un letrero en cada cuarto"},
        "why": {"en": "Most of what you are asked in a day is on a drawing or a selection sheet, and the person asking is standing in the room with a phone. A sign on the wall answers it there.",
                "es": "Casi todo lo que te preguntan en un día está en un plano o en una hoja de selecciones, y quien pregunta está parado en el cuarto con un teléfono. Un letrero en la pared lo contesta ahí."},
        "steps": {"en": ["Open **Signs** (in Site). Fill in **On every sign**: company, permit number, your name and phone, and the site rules.",
                         "Under **What a scan can open**, tick only the sheets people build from. Anyone who scans a sign, or a photo of one, sees these without signing in.",
                         "Press **Make the link**. Give it an end date under **Stops working after**.",
                         "Under **Each room**, type that room's finishes and fixtures, one to a line (\"Floor: 5 in. white oak\"), and anything else you would be asked.",
                         "Press **Make signs**, download the PDF, print, and post one by each door.",
                         "A question sent from a sign lands in **Review**, **Questions**, with who asked and which room.",
                         "If a sign gets passed around or a sub leaves the job, use **Replace the link**. Every old sign stops working and you print new ones.",
                         "The other views on the page work the same way. **Gate**: one sign at the entrance where the crew signs in each day, drivers record deliveries and anyone reports a hazard. Sign-ins fill the daily report's manpower.",
                         "**Hold tags** go on work that must not be covered; scanning one shows DO NOT COVER or OK TO COVER. **Shutoffs** tags the water main, gas and panel.",
                         "**Owners** has its own link for the walkthrough (punch items room by room) and the house manual. **Neighbors** has a third link for a notice of what is coming on the street. A code from one link never opens another's pages.",
                         "**Site log** shows each day: who signed in, deliveries, check-outs, and any hazard not yet dealt with."],
                  "es": ["Abre **Signs** (en Site). Llena **On every sign**: empresa, número de permiso, tu nombre y teléfono, y las reglas del sitio.",
                         "En **What a scan can open**, marca solo las hojas con las que se construye. Cualquiera que escanee un letrero, o una foto de uno, las ve sin iniciar sesión.",
                         "Presiona **Make the link**. Ponle fecha de término en **Stops working after**.",
                         "En **Each room**, escribe los acabados y accesorios de ese cuarto, uno por renglón (\"Floor: 5 in. white oak\"), y cualquier otra cosa que te preguntarían.",
                         "Presiona **Make signs**, descarga el PDF, imprime y coloca uno junto a cada puerta.",
                         "Una pregunta enviada desde un letrero llega a **Review**, **Questions**, con quién preguntó y en qué cuarto.",
                         "Si un letrero se comparte de más o un subcontratista deja la obra, usa **Replace the link**. Todos los letreros viejos dejan de funcionar e imprimes nuevos.",
                         "Las otras vistas de la página funcionan igual. **Gate**: un letrero en la entrada donde la cuadrilla se registra cada día, los choferes anotan entregas y cualquiera reporta un riesgo. Los registros llenan la mano de obra del reporte diario.",
                         "**Hold tags** van sobre trabajo que no debe cubrirse; al escanear una muestra DO NOT COVER u OK TO COVER. **Shutoffs** etiqueta la llave general de agua, el gas y el tablero.",
                         "**Owners** tiene su propio enlace para el recorrido final (pendientes cuarto por cuarto) y el manual de la casa. **Neighbors** tiene un tercer enlace para un aviso de lo que viene en la calle. Un código de un enlace nunca abre las páginas de otro.",
                         "**Site log** muestra cada día: quién se registró, entregas, salidas, y cualquier riesgo aún sin atender."]},
    },
    "finishes": {
        "tab": "Finishes",
        "title": {"en": "The finish schedule", "es": "El programa de acabados"},
        "why": {"en": "\"Which white?\" gets asked more than any structural question, and the answer is usually in an email. A finish schedule puts every room's surfaces and fixtures in one table the owner signs and the trades build from.",
                "es": "\"¿Cuál blanco?\" se pregunta más que cualquier duda estructural, y la respuesta suele estar en un correo. Un programa de acabados pone las superficies y accesorios de cada cuarto en una tabla que el dueño firma y con la que los oficios construyen."},
        "steps": {"en": ["Open **Finishes** (in Office) and press **Start the grid**. Each room gets floor, base, walls, ceiling, trim and doors; kitchens and baths also get cabinets, countertop and tile.",
                         "Fill in **Product**, **Color** and **Sheen or finish** with the owner. Type one cell and drag its corner to fill a column down.",
                         "A line with no product is a decision still to make. **Still to decide only** shows just those.",
                         "To tie a line to a decision on the Selections page, choose it under **Selection line**. Filling in the product marks that selection Selected. The allowance and cost stay on Selections.",
                         "**Fixtures** is for things that are bought, not applied: faucets, lights, appliances, hardware. Set **By** to who supplies each one.",
                         "**The whole schedule** shows every room at once and makes the PDF, which has a line for the owner to sign, and an Excel copy.",
                         "Every decided line shows on that room's sign and in the owners' house manual by itself."],
                  "es": ["Abre **Finishes** (en Office) y presiona **Start the grid**. Cada cuarto recibe piso, zoclo, muros, plafón, molduras y puertas; cocinas y baños también gabinetes, cubierta y azulejo.",
                         "Llena **Product**, **Color** y **Sheen or finish** con el dueño. Escribe una celda y arrastra su esquina para llenar la columna hacia abajo.",
                         "Un renglón sin producto es una decisión pendiente. **Still to decide only** muestra solo esos.",
                         "Para ligar un renglón a una decisión de la página Selections, elígela en **Selection line**. Al llenar el producto, esa selección se marca Selected. La partida y el costo se quedan en Selections.",
                         "**Fixtures** es para lo que se compra, no lo que se aplica: llaves, lámparas, electrodomésticos, herrajes. Pon en **By** quién suministra cada uno.",
                         "**The whole schedule** muestra todos los cuartos a la vez y genera el PDF, con una línea para la firma del dueño, y una copia en Excel.",
                         "Cada renglón decidido aparece solo en el letrero de ese cuarto y en el manual de la casa del dueño."]},
    },
    "notes": {
        "tab": "Notes",
        "title": {"en": "Notes and photos", "es": "Notas y fotos"},
        "why": {"en": "For the things that only live in your head, and the pictures that prove what was there.",
                "es": "Para lo que solo traes en la cabeza, y las fotos que prueban lo que había."},
        "steps": {"en": ["Open **Notes**, type the note and give it a due date if it has one. Today shows it when it's close.",
                         "Tick a note when it's done. It is kept, not deleted.",
                         "Open **Photos** and **Add photos and videos**. Choose the room under **File under**, so every picture is filed where it was taken. Star the ones that matter; **Starred** at the top shows only those.",
                         "In the Plan Room, **Track**, then **Photo**, attaches a picture to a wall or item before it gets covered."],
                  "es": ["Abre **Notes**, escribe la nota y ponle fecha si la tiene. Today la muestra cuando se acerca.",
                         "Marca la nota cuando esté hecha. Se conserva, no se borra.",
                         "Abre **Photos** y **Add photos and videos**. Elige el cuarto en **File under**, para que cada foto quede archivada donde se tomó. Marca con estrella las importantes; **Starred**, arriba, muestra solo esas.",
                         "En el Plan Room, **Track** y luego **Photo** adjunta una foto a un muro o elemento antes de que se cubra."]},
        "device": {"phone": {"en": "On a phone, the photo buttons let you take a picture or pick one from your library.",
                             "es": "En teléfono, los botones de foto te dejan tomar una foto o elegir una de tu galería."}},
    },
}

# The lessons each role lives in, in the order that suits them. Anything not
# listed is still offered at the end, marked extra.
CORE = {
    "super": ["start", "planroom", "precon", "signs", "finishes", "sets", "today", "schedule", "schedcheck", "lookahead", "track", "punch", "inspect", "daily", "changes", "markup", "blocking",
              "directory", "notes"],
    "pm": ["start", "planroom", "precon", "finishes", "today", "schedule", "schedcheck", "lookahead", "submittals", "rfi", "changes", "directory", "markup", "revisions", "ai",
           "money", "closeout"],
    "contractor": ["start", "today", "schedule", "schedcheck", "lookahead", "track", "changes", "directory", "submittals", "money", "punch", "closeout"],
    "other": ["start", "planroom", "precon", "sets", "today", "schedule", "schedcheck", "lookahead", "measure", "markup", "track", "punch", "inspect", "daily",
              "submittals", "rfi", "changes", "directory", "ai", "blocking", "money", "revisions", "closeout", "notes", "keeping"],
}
BY_GOAL = {"track": ["track", "inspect"], "subs": ["directory", "punch"],
           "paper": ["rfi", "submittals", "daily"], "check": ["ai", "blocking", "revisions"],
           "money": ["measure", "money", "schedcheck"]}


# What a lesson says instead on a plan without the AI tools.
# {lesson: {step number: the words to use, or None to leave the step out}}
NO_AI = {
    "schedule": {0: {
        "en": "Open **Schedule**. If you already have a schedule, open **Import a schedule** and upload it: "
              "an Excel workbook, a .csv, or a Microsoft Project XML file. If you don't, type your "
              "activities into the schedule table.",
        "es": "Abre **Schedule**. Si ya tienes un programa, abre **Import a schedule** y súbelo: un libro "
              "de Excel, un .csv o un archivo XML de Microsoft Project. Si no, escribe tus actividades "
              "en la tabla del programa."}},
    "daily": {2: {"en": "Type the work done.", "es": "Escribe el trabajo realizado."}, 3: None},
    "rfi": {1: {"en": "Click **Review RFI**. Read it over and correct it before it goes out.",
                "es": "Haz clic en **Review RFI**. Léelo y corrígelo antes de enviarlo."}},
}


# Where things sit in the tidy layout (tabs in groups, the AI panel on a switch).
TIDY = [
    ("Open **Schedule** and switch the view at the top to **Look-ahead**.", "Open **Schedule**, then **Look-ahead**."),
    ("Abre **Schedule** y cambia la vista de arriba a **Look-ahead**.", "Abre **Schedule** y luego **Look-ahead**."),
    ("In the left panel, choose the scope", "Press **AI panel** at the top to open it. In the panel, choose the scope"),
    ("En el panel izquierdo, elige el alcance", "Presiona **AI panel** arriba para abrirlo. En el panel, elige el alcance"),
    ("This one is in the panel on the left side of the screen.",
     "This one is in the panel that **AI panel** (or **Find**) at the top opens."),
    ("Esta está en el panel del lado izquierdo de la pantalla.",
     "Esta está en el panel que abre **AI panel** (o **Find**) arriba."),
    ("from the **Tutorial** button", "from **Menu**, **Tutorial**"),
]
TIDY_TAB = {"lookahead": "Look-ahead"}


def tidy(text):
    if ui.CLASSIC or not isinstance(text, str):
        return text
    for old, new in TIDY:
        text = text.replace(old, new)
    return text


def steps(lid, lang):
    """A lesson's steps as this copy's plan should read them."""
    out = [tidy(x) for x in LESSONS[lid]["steps"][lang]]
    if plans.has_ai():
        return out
    swap = NO_AI.get(lid, {})
    return [swap[k][lang] if k in swap else text
            for k, text in enumerate(out) if not (k in swap and swap[k] is None)]


def in_plan(lid):
    """Is this lesson about something this copy's plan includes?"""
    lesson = LESSONS[lid]
    if lesson.get("side") and not plans.has_ai():
        return False                                    # the lesson on the AI side panel
    return lesson.get("tab") is None or plans.has_tab(lesson["tab"])


def plan(profile):
    """-> (lesson ids in order, how many of them are the core for this person)."""
    role = profile.get("role") if profile.get("role") in CORE else "other"
    core = [x for x in CORE[role] if in_plan(x)]
    lead = [x for x in ("start", "planroom") if x in core] or ["start"]
    wanted = []
    for g in profile.get("goals") or []:
        for x in BY_GOAL.get(g, []):
            if x not in wanted and x not in lead and in_plan(x):
                wanted.append(x)
    order = lead + wanted + [x for x in core if x not in lead and x not in wanted]
    n_core = len(order)
    order += [x for x in LESSONS if x not in order and in_plan(x)]
    return order, n_core


def _t(key, lang):
    return tidy(T[key].get(lang) or T[key]["en"])


def tips(lesson, profile, lang):
    """The extra lines this person gets on this lesson -> [(label, text)]."""
    out = []
    for field, key, label in (("role", profile.get("role"), "for_you"), ("device", profile.get("device"), "tip"),
                              ("set", profile.get("set"), "tip")):
        text = (lesson.get(field) or {}).get(key)
        if text:
            out.append((_t(label, lang), text[lang]))
    if lesson.get("all"):
        out.append((_t("tip", lang), lesson["all"][lang]))
    return out


def active():
    return bool(st.session_state.get("_tour"))


def open_welcome():
    st.session_state._tour_open = True


@st.dialog("Site Pilot", width="large")
def _welcome(auto, on_no_auto):
    prev = st.session_state.get("_tour") or {}
    lang = st.radio(f"{T['pick_lang']['en']} / {T['pick_lang']['es']}", list(LANGS), format_func=LANGS.get,
                    index=list(LANGS).index(prev.get("lang", "en")), horizontal=True, key="tour_lang")
    st.markdown(_t("welcome", lang))
    if _t("english_ui", lang):
        st.caption(_t("english_ui", lang))
    pick = lambda d: (lambda k: d[k][lang])
    c1, c2 = st.columns(2)
    role = c1.radio(_t("q_role", lang), list(ROLES), format_func=pick(ROLES), key="tour_role",
                    index=list(ROLES).index(prev.get("role", "super")))
    device = c2.radio(_t("q_device", lang), list(DEVICES), format_func=pick(DEVICES), key="tour_device",
                      index=list(DEVICES).index(prev.get("device", "computer")))
    kind = c2.radio(_t("q_set", lang), list(SETS), format_func=pick(SETS), key="tour_set",
                    index=list(SETS).index(prev.get("set", "full")))
    goals = st.pills(_t("q_goals", lang), list(GOALS), format_func=pick(GOALS), selection_mode="multi",
                     default=[g for g in prev.get("goals", []) if g in GOALS], key="tour_goals") or []
    off = st.checkbox(_t("no_auto", lang), key="tour_off") if auto else False
    b1, b2, _ = st.columns([2, 1.2, 3])
    if b1.button(_t("start", lang), type="primary", key="tour_go", **compat.stretch()):
        st.session_state._tour = {"lang": lang, "role": role, "device": device, "set": kind,
                                  "goals": list(goals), "i": 0}
        if off and on_no_auto:
            on_no_auto()
        st.rerun()
    if b2.button(_t("later", lang), key="tour_later", **compat.stretch()):
        if off and on_no_auto:
            on_no_auto()
        st.rerun()


def welcome(auto=False, on_no_auto=None):
    """Show the pop-up if it was asked for (the Tutorial button) or is due
    (auto: the first open of a licensed copy this session)."""
    asked = st.session_state.pop("_tour_open", False)
    due = auto and not st.session_state.get("_tour_offered") and not active()
    if asked or due:
        st.session_state._tour_offered = True
        _welcome(due and not asked, on_no_auto)


def panel(has_drawings, tabs=()):
    """The lesson card. Returns the name of a tab to go to, or None."""
    tour = st.session_state.get("_tour")
    if not tour:
        return None
    lang = tour.get("lang", "en")
    order, n_core = plan(tour)
    i = max(0, min(int(tour.get("i", 0)), len(order)))
    go = None
    with st.container(border=True, key="tour_card"):
        if i >= len(order):
            st.markdown(f"### {_t('done_title', lang)}")
            st.markdown(_t("done_body", lang))
            c1, c2, _ = st.columns([1.6, 2.6, 4])
            if c1.button(_t("close", lang), type="primary", key="tour_close_end", **compat.stretch()):
                st.session_state.pop("_tour", None)
                st.rerun()
            if c2.button(_t("again", lang), key="tour_again", **compat.stretch()):
                open_welcome()
                st.rerun()
            return None
        lid = order[i]
        lesson = LESSONS[lid]
        extra = f" · {_t('extra', lang)}" if i >= n_core else ""
        head, pick = st.columns([5, 2.4], vertical_alignment="center")
        head.markdown(f":orange[**TUTORIAL · {_t('lesson', lang).upper()} {i + 1} {_t('of', lang).upper()} "
                      f"{len(order)}{extra.upper()}**]")
        head.markdown(f"### {lesson['title'][lang]}")
        jump = pick.selectbox(_t("jump", lang), range(len(order)), index=i, key=f"tour_jump_{i}_{lang}",
                              format_func=lambda k: f"{k + 1}. {LESSONS[order[k]]['title'][lang]}",
                              label_visibility="collapsed")
        if jump != i:
            tour["i"] = jump
            st.rerun()
        st.progress((i + 1) / len(order))
        st.markdown(f"**{_t('why', lang)}:** {lesson['why'][lang]}")
        st.markdown("\n".join(f"{k + 1}. {s}" for k, s in enumerate(steps(lid, lang))))
        for more in lesson.get("more", []):
            with st.expander(more["title"][lang]):
                st.markdown(more["intro"][lang])
                st.markdown("\n".join(f"{k + 1}. {x}" for k, x in enumerate(more["steps"][lang])))
        for label, text in tips(lesson, tour, lang):
            st.info(f"**{label}:** {text}")
        tab = lesson.get("tab")
        if not ui.CLASSIC:
            tab = TIDY_TAB.get(order[i], tab)
        needs = bool(tab or lesson.get("side"))
        if needs and not has_drawings:
            st.caption(_t("need_project", lang))
        elif lesson.get("side"):
            st.caption(_t("side_panel", lang))
        b1, b2, b3, _, b5, b6 = st.columns([1, 2.2, 1.7, 1.2, 1.3, 1.5], vertical_alignment="center")
        if b1.button(_t("back", lang), key="tour_back", disabled=i == 0, **compat.stretch()):
            tour["i"] = i - 1
            st.rerun()
        if tab and tab in tabs and has_drawings:
            if b2.button(f"{_t('go', lang)} {tab}", key="tour_goto", **compat.stretch()):
                go = tab
        last = i == len(order) - 1
        if b3.button(_t("finish" if last else "next", lang), type="primary", key="tour_next", **compat.stretch()):
            tour["i"] = i + 1
            st.rerun()
        other = "es" if lang == "en" else "en"
        if b5.button(LANGS[other], key="tour_lang_swap", **compat.stretch()):
            tour["lang"] = other
            st.rerun()
        if b6.button(_t("close", lang), key="tour_close", **compat.stretch()):
            st.session_state.pop("_tour", None)
            st.rerun()
    return go
