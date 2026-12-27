CREATE TABLE IF NOT EXISTS public.requests (
    request_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    raw_input text NOT NULL,
    filename text,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','processing','done','failed')),
    structured_text jsonb, results jsonb, error_message text,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.requests
    ADD COLUMN IF NOT EXISTS filename text,
    ADD COLUMN IF NOT EXISTS error_message text,
    ADD COLUMN owner_id uuid REFERENCES auth.users(id) ON DELETE RESTRICT,
    ADD COLUMN review_complete boolean NOT NULL DEFAULT false,
    ADD COLUMN review_version integer NOT NULL DEFAULT 0 CHECK (review_version >= 0);
-- Permit legacy NULL ownership only on existing rows.
ALTER TABLE public.requests ADD CONSTRAINT medcode_owner_required CHECK(owner_id IS NOT NULL) NOT VALID;
CREATE INDEX medcode_queue ON public.requests(owner_id,created_at DESC);
CREATE INDEX medcode_status ON public.requests(owner_id,status,created_at DESC);
CREATE INDEX medcode_reviewed ON public.requests(owner_id,request_id) WHERE review_complete;

DO $create$
DECLARE key_type text;
BEGIN
IF to_regclass('public.corrections') IS NULL THEN
SELECT format_type(atttypid,atttypmod) INTO key_type FROM pg_attribute
WHERE attrelid='public.requests'::regclass AND attname='request_id';
EXECUTE format($ddl$CREATE TABLE public.corrections (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id %s NOT NULL REFERENCES public.requests(request_id),
    original_text_span text, model_code text, coder_corrected_code text,
    created_at timestamptz NOT NULL DEFAULT now()
)$ddl$,key_type);
END IF;
END $create$;
ALTER TABLE public.corrections ADD COLUMN review_version integer CHECK(review_version > 0);
CREATE INDEX medcode_changes ON public.corrections(request_id,review_version);
-- Derive the request key type from the installation, including older text IDs.
CREATE TABLE public.medcode_reviews AS
    SELECT request_id,owner_id,review_version FROM public.requests WITH NO DATA;
ALTER TABLE public.medcode_reviews
    ADD PRIMARY KEY(request_id,review_version),
    ADD FOREIGN KEY(request_id) REFERENCES public.requests(request_id),
    ALTER COLUMN owner_id SET NOT NULL,
    ADD FOREIGN KEY(owner_id) REFERENCES auth.users(id),
    ADD COLUMN decisions jsonb NOT NULL CHECK(jsonb_typeof(decisions)='array'),
    ADD COLUMN recorded_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX medcode_reviewer ON public.medcode_reviews(owner_id,recorded_at DESC);

ALTER TABLE public.requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.corrections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.medcode_reviews ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.requests,public.corrections,public.medcode_reviews FROM PUBLIC,anon,authenticated;
GRANT SELECT ON public.requests TO authenticated;
GRANT SELECT,INSERT,UPDATE ON public.requests TO service_role;
GRANT SELECT,INSERT ON public.corrections,public.medcode_reviews TO service_role;
-- Restrictive policies also constrain any pre-existing permissive policies.
CREATE POLICY medcode_boundary ON public.requests AS RESTRICTIVE FOR ALL TO anon,authenticated
    USING (owner_id=(SELECT auth.uid())) WITH CHECK(false);
CREATE POLICY medcode_read ON public.requests FOR SELECT TO authenticated
    USING (owner_id=(SELECT auth.uid()));
CREATE POLICY medcode_hide_changes ON public.corrections AS RESTRICTIVE FOR ALL TO anon,authenticated
    USING(false) WITH CHECK(false);
CREATE POLICY medcode_hide_history ON public.medcode_reviews AS RESTRICTIVE FOR ALL TO anon,authenticated
    USING(false) WITH CHECK(false);

CREATE FUNCTION public.medcode_review(p_owner uuid,p_id text,p_version integer,p_results jsonb,p_changes jsonb)
RETURNS integer LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
DECLARE
    target public.requests.request_id%TYPE := p_id;
    previous public.requests%ROWTYPE;
    inserted integer;
BEGIN
    SELECT * INTO previous FROM public.requests
        WHERE request_id=target AND owner_id=p_owner AND status='done' FOR UPDATE;
    IF NOT FOUND OR previous.review_version IS DISTINCT FROM p_version THEN RETURN -1; END IF;
    IF p_version>0 AND previous.results::jsonb=p_results THEN RETURN 0; END IF;
    UPDATE public.requests SET results=p_results,review_version=p_version+1,
        review_complete=jsonb_array_length(p_results)>0 AND NOT EXISTS (
            SELECT 1 FROM jsonb_array_elements(p_results) AS item
            WHERE COALESCE(item->>'status','') NOT IN ('approved','corrected'))
        WHERE request_id=target AND owner_id=p_owner;
    INSERT INTO public.medcode_reviews(request_id,owner_id,review_version,decisions)
    SELECT target,p_owner,p_version+1,COALESCE(jsonb_agg(jsonb_build_object(
        'position',ord,'status',item->>'status','model_code',item->>'matched_code',
        'corrected_code',item->>'corrected_code') ORDER BY ord),'[]'::jsonb)
    FROM jsonb_array_elements(p_results) WITH ORDINALITY AS d(item,ord);
    INSERT INTO public.corrections(request_id,original_text_span,model_code,coder_corrected_code,review_version)
    SELECT target,c.original_text_span,c.model_code,c.coder_corrected_code,p_version+1
    FROM jsonb_to_recordset(p_changes) AS c(original_text_span text,model_code text,coder_corrected_code text);
    GET DIAGNOSTICS inserted = ROW_COUNT;
    RETURN inserted;
END;
$$;
REVOKE ALL ON FUNCTION public.medcode_review(uuid,text,integer,jsonb,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.medcode_review(uuid,text,integer,jsonb,jsonb) TO service_role;
NOTIFY pgrst, 'reload schema';

DO $realtime$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_publication WHERE pubname='supabase_realtime' AND NOT puballtables)
       AND NOT EXISTS (SELECT 1 FROM pg_publication_tables WHERE pubname='supabase_realtime'
                       AND schemaname='public' AND tablename='requests') THEN
        ALTER PUBLICATION supabase_realtime ADD TABLE public.requests;
    END IF;
END $realtime$;
