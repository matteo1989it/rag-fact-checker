# Prompt e iterazioni GenAI

## Obiettivo

Realizzare un MVP production-minded per una web app di chatbot con fact-checking basato su PDF caricati dall'utente.

## Prompt principale

Ho chiesto a un assistente AI di progettare e implementare una web app React con backend Python FastAPI. L'app deve permettere a un utente di inviare una domanda, allegare uno o piu PDF, ricevere una risposta generata o mockata dal backend e visualizzare i documenti correlati per fact-checking.

Vincoli indicati:

- backend in Python con FastAPI;
- frontend in React;
- esecuzione tramite Docker e Docker Compose;
- cache delle risposte gia generate;
- gestione corretta di richieste concorrenti;
- LLM mockato di default, con adapter reale opzionale e configurabile;
- documentazione delle assunzioni, dei limiti e dell'evoluzione verso produzione;
- test backend e frontend proporzionati al rischio.

## Iterazione architetturale

Ho chiesto di mantenere l'MVP semplice ma estendibile, evitando orchestratori pesanti. La soluzione proposta separa:

- API FastAPI;
- service di orchestrazione chat;
- cache e lock sostituibili;
- pipeline interna con nodi indipendenti per ingestion, retrieval, generation e fact-checking;
- adapter LLM mock o OpenAI-compatible;
- frontend React con upload PDF e pannello documenti correlati.

## Iterazione hardening MVP

Dopo una review tecnica, ho chiesto di rafforzare il progetto senza trasformarlo in una piattaforma RAG completa. Le modifiche richieste sono state:

- rendere Docker Compose riproducibile usando default mock tracciati nel repository;
- sostituire la preview unica dei PDF con chunking testuale minimale e riferimento pagina;
- rafforzare i test su PDF reali, concorrenza e cache key;
- impedire fallback Redis silenzioso in produzione;
- aggiungere error handling controllato per timeout di lock;
- pulire la documentazione e indicare i limiti noti dell'MVP.

## Tradeoff accettati

- Retrieval lessicale invece di embeddings, per rimanere nel perimetro MVP.
- Nessuna persistenza documentale: i PDF restano in memoria per la singola richiesta.
- Nessuna job queue durable: l'interfaccia esiste, ma l'implementazione locale coalesces richieste identiche in-process.
- LLM reale opzionale, non richiesto per test e CI.

## Iterazione async e standard team

Ho chiesto di avvicinare il progetto alle aspettative di un Backend Software Engineer GenAI, senza introdurre persistenza SQL/NoSQL nell'MVP.

Le modifiche richieste sono state:

- aggiungere endpoint asincroni submit/poll per la chat;
- introdurre un worker in-process e un'interfaccia sostituibile da SQS, Pub/Sub, Service Bus, ARQ o Celery;
- mantenere `/api/chat` sincrono per semplicit� di demo;
- rendere il retrieval sostituibile tramite un protocollo dedicato;
- aggiungere tracing/logging leggero per le fasi ingestion, retrieval, generation e fact-checking;
- aggiornare documentazione e test senza usare Mongo, Postgres o SQLite.
