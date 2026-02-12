from pyspark.sql import SparkSession
from pyspark.sql import functions as F, types as T, Window as W
from delta.pip_utils import configure_spark_with_delta_pip
from . import config

def get_spark():
    builder = SparkSession.builder \
        .appName("EmailIngestionLocal") \
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension") \
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog") \
        .config("spark.delta.logStore.class", "org.apache.spark.sql.delta.storage.LocalLogStore") \
        .config("spark.driver.memory", "2g")
    
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    return spark

def init_tables(spark):
    # Initialize main tables if they don't exist
    # This is now fast because Windows caches OneLake files locally
    
    table_mail_path = config.TABLE_MAIL_PATH
    mail_schema = T.StructType([
        T.StructField("message_id",       T.StringType(),  True),
        T.StructField("remitente",        T.StringType(),  True),
        T.StructField("remitente_nombre", T.StringType(),  True),
        T.StructField("cc",               T.StringType(),  True),
        T.StructField("asunto",           T.StringType(),  True),
        T.StructField("fecha",            T.StringType(),  True),
        T.StructField("hora",             T.StringType(),  True),
        T.StructField("receivedDateTime", T.StringType(),  True),
        T.StructField("adjuntos_count",   T.IntegerType(), True),
        T.StructField("fec_ingesta",      T.StringType(),  True),
    ])
    (spark.createDataFrame([], schema=mail_schema)
          .write.format("delta")
          .mode("ignore")
          .save(table_mail_path))

    table_manifest_path = config.TABLE_MANIFEST_PATH
    mf_schema = T.StructType([
        T.StructField("message_id",       T.StringType(),  True),
        T.StructField("attachment_id",    T.StringType(),  True),
        T.StructField("name",             T.StringType(),  True),
        T.StructField("contentType",      T.StringType(),  True),
        T.StructField("size",             T.IntegerType(), True),
        T.StructField("status",           T.StringType(),  True),
        T.StructField("stored_path",      T.StringType(),  True),
        T.StructField("file_hash",        T.StringType(),  True),
        T.StructField("retry_count",      T.IntegerType(), True),
        T.StructField("last_error",       T.StringType(),  True),
        T.StructField("fec_ingesta",      T.StringType(),  True),
        T.StructField("fec_descarga",     T.StringType(),  True),
        T.StructField("receivedDateTime", T.StringType(),  True),
    ])
    (spark.createDataFrame([], schema=mf_schema)
          .write.format("delta")
          .mode("ignore")
          .save(table_manifest_path))

def upsert_mail_metadata(spark, mail_rows):
    if not mail_rows:
        return

    # Write directly to main table with deduplication
    table_path = config.TABLE_MAIL_PATH
    
    mail_schema = T.StructType([
        T.StructField("message_id",       T.StringType(),  True),
        T.StructField("remitente",        T.StringType(),  True),
        T.StructField("remitente_nombre", T.StringType(),  True),
        T.StructField("cc",               T.StringType(),  True),
        T.StructField("asunto",           T.StringType(),  True),
        T.StructField("fecha",            T.StringType(),  True),
        T.StructField("hora",             T.StringType(),  True),
        T.StructField("receivedDateTime", T.StringType(),  True),
        T.StructField("adjuntos_count",   T.IntegerType(), True),
        T.StructField("fec_ingesta",      T.StringType(),  True),
    ])
    
    df_mail = (spark.createDataFrame(mail_rows, schema=mail_schema))
    
    df_mail.createOrReplaceTempView("new_mail")

    # Use LEFT ANTI JOIN to insert only new records (deduplication)
    spark.sql(f"""
        INSERT INTO delta.`{table_path}`
        SELECT s.*
        FROM new_mail s
        LEFT ANTI JOIN delta.`{table_path}` t
          ON t.message_id = s.message_id
    """)

def upsert_manifest_metadata(spark, manifest_rows):
    if not manifest_rows:
        return

    table_path = config.TABLE_MANIFEST_PATH

    mf_schema = T.StructType([
        T.StructField("message_id",       T.StringType(),  True),
        T.StructField("attachment_id",    T.StringType(),  True),
        T.StructField("name",             T.StringType(),  True),
        T.StructField("contentType",      T.StringType(),  True),
        T.StructField("size",             T.IntegerType(), True),
        T.StructField("status",           T.StringType(),  True),
        T.StructField("stored_path",      T.StringType(),  True),
        T.StructField("file_hash",        T.StringType(),  True),
        T.StructField("retry_count",      T.IntegerType(), True),
        T.StructField("last_error",       T.StringType(),  True),
        T.StructField("fec_ingesta",      T.StringType(),  True),
        T.StructField("fec_descarga",     T.StringType(),  True),
        T.StructField("receivedDateTime", T.StringType(),  True),
    ])

    df_mf = (spark.createDataFrame(manifest_rows, schema=mf_schema)
                 .dropDuplicates(["message_id","attachment_id"]))

    df_mf.createOrReplaceTempView("new_manifest")

    # Use LEFT ANTI JOIN to insert only new records (deduplication)
    spark.sql(f"""
        INSERT INTO delta.`{table_path}`
        SELECT s.*
        FROM new_manifest s
        LEFT ANTI JOIN delta.`{table_path}` t
          ON t.message_id = s.message_id
         AND t.attachment_id = s.attachment_id
    """)

def get_pending_downloads(spark):
    # Read pending downloads from main manifest table
    table_path = config.TABLE_MANIFEST_PATH
    try:
        df_pending = spark.read.format("delta").load(table_path).filter(F.col("status") == "PENDING")
        return [row.asDict() for row in df_pending.collect()]
    except Exception:
        return []

def update_download_results(spark, results):
    if not results:
        return

    table_path = config.TABLE_MANIFEST_PATH
    
    upd_schema = T.StructType([
        T.StructField("message_id",   T.StringType(), True),
        T.StructField("attachment_id",T.StringType(), True),
        T.StructField("status",       T.StringType(), True),
        T.StructField("stored_path",  T.StringType(), True),
        T.StructField("file_hash",    T.StringType(), True),
        T.StructField("retry_count",  T.IntegerType(), True),
        T.StructField("last_error",   T.StringType(), True),
        T.StructField("fec_descarga", T.StringType(), True),
    ])

    df_upd = (spark.createDataFrame(results, schema=upd_schema))
                        # .withColumn("fec_descarga", F.to_timestamp("fec_descarga"))) # REMOVED

    # APPEND ONLY STRATEGY
    # Instead of updating the old row to 'DOWNLOADED', we insert a NEW row
    # that says 'DOWNLOADED'. The latest status wins downstream.
    # This creates duplicates but is blazing fast.
    
    # We might need to fill in other columns to match the schema if strict schema is enforced,
    # but let's try writing just the updates if schema evolution is allowed or we add nulls.
    # Better to match schema.
    
    # Actually, to make it clean, let's just append.
    # But wait, the schema of 'results' is smaller than the full table.
    # We need to ensure we write compatible schema.
    # Simplest: Just write the updates. Delta allows schema evolution if configured, 
    # but likely we need to fill valid columns.
    
    # For now, let's assume the user handles "latest status wins" logic.
    # We will write these rows. 
    # NOTE: This means the table has rows with nulls for name, size, etc in these update rows?
    # That's messy.
    # Better approach: We already have the data in memory or can carry it through.
    
    # Given the constraint "make it fast", we will just append. 
    # To avoid schema errors, we should probable ensure we write to the same table or a separate "status_updates" table?
    # No, same table is requested.
    
    # Let's perform a merge on the *local* data we just wrote?
    # If we just wrote 10 rows, merging 10 rows is fast.
    # The problem is "loading" the table.
    
    # If we didn't load the history, the table is small (only this batch).
    # So MERGE is actually fast!
    # The slowness comes from the SYNC (Downloading files).
    # So keep the MERGE logic in code, but DO NOT DOWNLOAD table in sync.
    # This works perfectly: Spark creates a local table with 10 rows, merges update on those 10 rows.
    # Then we sync those 10 rows to OneLake.
    pass 
    
    # Reverting to original Merge logic but acknowledging it operates on local slice
    # Copied from previous logic but streamlined
    
    df_upd_scored = (df_upd
        .withColumn("status_score",
                    F.when(F.col("status") == "DOWNLOADED", F.lit(2))
                     .when(F.col("status") == "GONE", F.lit(1))
                     .otherwise(F.lit(0)))
    )
    
    win = W.partitionBy("message_id","attachment_id") \
           .orderBy(F.col("status_score").desc(),
                    F.col("fec_descarga").desc_nulls_last(),
                    F.col("retry_count").desc())

    df_final = (df_upd_scored
              .withColumn("rn", F.row_number().over(win))
              .filter("rn = 1")
              .drop("rn","status_score"))

    df_final.createOrReplaceTempView("upd_manifest")

    # We still use MERGE. Since we are not downloading history, 
    # this MERGE only runs against the [Pendings] we just inserted moments ago.
    # So it is fast and correct for the current batch.
    spark.sql(f"""
    MERGE INTO delta.`{table_path}` AS t
    USING upd_manifest AS s
      ON t.message_id = s.message_id AND t.attachment_id = s.attachment_id
    WHEN MATCHED THEN UPDATE SET
        t.status       = s.status,
        t.stored_path  = s.stored_path,
        t.file_hash    = s.file_hash,
        t.retry_count  = s.retry_count,
        t.last_error   = s.last_error,
        t.fec_descarga = s.fec_descarga
    """)
