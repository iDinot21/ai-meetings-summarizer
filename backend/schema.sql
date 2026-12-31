-- WARNING: This schema is for context only and is not meant to be run.
-- Table order and constraints may not be valid for execution.

CREATE TABLE public.agents (
  id bigint NOT NULL DEFAULT nextval('agents_id_seq'::regclass),
  user_id bigint NOT NULL,
  name character varying NOT NULL,
  description text,
  provider character varying NOT NULL CHECK (provider::text = ANY (ARRAY['openai'::character varying]::text[])),
  prompt_template text NOT NULL,
  model_name character varying,
  is_active boolean DEFAULT true,
  created_at timestamp with time zone DEFAULT now(),
  updated_at timestamp with time zone DEFAULT now(),
  CONSTRAINT agents_pkey PRIMARY KEY (id),
  CONSTRAINT agents_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id)
);
CREATE TABLE public.pinecone_vectors (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  recording_id bigint NOT NULL,
  vector_id character varying NOT NULL UNIQUE,
  indexed_at timestamp with time zone NOT NULL DEFAULT now(),
  chunk_index integer,
  speaker character varying,
  metadata jsonb,
  CONSTRAINT pinecone_vectors_pkey PRIMARY KEY (id),
  CONSTRAINT pinecone_vectors_recording_id_fkey FOREIGN KEY (recording_id) REFERENCES public.recordings(id)
);
CREATE TABLE public.recording_participants (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  recording_id bigint NOT NULL,
  user_id bigint,
  is_internal boolean NOT NULL DEFAULT true,
  participant_name character varying,
  speaker_label character varying,
  CONSTRAINT recording_participants_pkey PRIMARY KEY (id),
  CONSTRAINT recording_participants_recording_id_fkey FOREIGN KEY (recording_id) REFERENCES public.recordings(id),
  CONSTRAINT recording_participants_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id)
);
CREATE TABLE public.recordings (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  upload_date timestamp with time zone NOT NULL DEFAULT now(),
  user_id bigint,
  filename character varying,
  original_filename character varying,
  file_path character varying,
  file_size bigint,
  duration real,
  status character varying,
  mimetype character varying,
  team_id bigint,
  CONSTRAINT recordings_pkey PRIMARY KEY (id),
  CONSTRAINT recordings_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id),
  CONSTRAINT recordings_team_id_fkey FOREIGN KEY (team_id) REFERENCES public.teams(id)
);
CREATE TABLE public.summaries (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  recording_id bigint NOT NULL,
  summary text,
  keywords text,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  summary_type character varying NOT NULL DEFAULT 'baseline'::character varying,
  agent_id bigint,
  provider character varying,
  model_name character varying,
  user_id bigint NOT NULL,
  CONSTRAINT summaries_pkey PRIMARY KEY (id),
  CONSTRAINT summaries_recording_id_fkey FOREIGN KEY (recording_id) REFERENCES public.recordings(id),
  CONSTRAINT summaries_agent_id_fkey FOREIGN KEY (agent_id) REFERENCES public.agents(id),
  CONSTRAINT summaries_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id)
);
CREATE TABLE public.team_members (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  team_id bigint,
  user_id bigint,
  joined_at timestamp with time zone NOT NULL DEFAULT now(),
  is_supervisor boolean DEFAULT false,
  CONSTRAINT team_members_pkey PRIMARY KEY (id),
  CONSTRAINT team_members_team_id_fkey FOREIGN KEY (team_id) REFERENCES public.teams(id),
  CONSTRAINT team_members_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id)
);
CREATE TABLE public.teams (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  name character varying NOT NULL,
  supervisor_id bigint,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  description text,
  parent_team_id bigint,
  status boolean NOT NULL DEFAULT true,
  CONSTRAINT teams_pkey PRIMARY KEY (id),
  CONSTRAINT fk_teams_supervisor FOREIGN KEY (supervisor_id) REFERENCES public.users(id),
  CONSTRAINT fk_teams_parent FOREIGN KEY (parent_team_id) REFERENCES public.teams(id)
);
CREATE TABLE public.transcriptions (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  recording_id bigint NOT NULL UNIQUE,
  transcription_text text,
  dialogues jsonb,
  language character varying,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  updated_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT transcriptions_pkey PRIMARY KEY (id),
  CONSTRAINT transcriptions_recording_id_fkey FOREIGN KEY (recording_id) REFERENCES public.recordings(id)
);
CREATE TABLE public.users (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  first_name character varying NOT NULL,
  last_name character varying NOT NULL,
  email character varying NOT NULL UNIQUE,
  password character varying NOT NULL,
  role smallint NOT NULL,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  state boolean NOT NULL DEFAULT true,
  CONSTRAINT users_pkey PRIMARY KEY (id)
);