-- Exact cosine ranking within one tenant. Both branches use a stable tie break.
WITH lexical AS (
    SELECT document, position,
           ts_rank_cd(terms, plainto_tsquery('simple', %(text)s)) AS score
      FROM retrieval.passages
     WHERE tenant = %(tenant)s AND terms @@ plainto_tsquery('simple', %(text)s)
     ORDER BY score DESC, document, position LIMIT 40
), nearest AS (
    SELECT document, position, features <=> %(vector)s::vector AS distance
      FROM retrieval.passages
     WHERE tenant = %(tenant)s
     ORDER BY distance, document, position LIMIT 40
), votes AS (
    SELECT document, position,
           1.0 / (60 + row_number() OVER (ORDER BY score DESC, document, position)) AS vote
      FROM lexical
    UNION ALL
    SELECT document, position,
           1.0 / (60 + row_number() OVER (ORDER BY distance, document, position))
      FROM nearest WHERE distance < 0.80
), merged AS (
    SELECT document, position, sum(vote) AS score
      FROM votes GROUP BY document, position
)
SELECT m.document, d.revision, m.position, p.body, m.score
  FROM merged m
  JOIN retrieval.passages p ON (p.tenant, p.document, p.position)
    = (%(tenant)s, m.document, m.position)
  JOIN retrieval.documents d ON d.tenant = p.tenant
 WHERE d.document = m.document AND d.digest IS NOT NULL
 ORDER BY m.score DESC, m.document, m.position
