import os
import logging
import pandas as pd
import joblib
import boto3
import json
import numpy as np

from dotenv import load_dotenv
from airflow.models import Variable
from airflow.providers.postgres.hooks.postgres import PostgresHook

load_dotenv()

logger = logging.getLogger(__name__)
access_key = Variable.get("S3_ACCESS_KEY_ID") 
secret_key = Variable.get("S3_SECRET_KEY")
S3_BUCKET = Variable.get("S3_BUCKET")
PREP_KEY = Variable.get("PREP_KEY")

def load_city_listings(schema, pg_hook):
    """
    Загружает listings для одного города через PostgresHook.
    """
    table_name = f"{schema}.smartscore_test_snapshot"
    query = f"""
    SELECT id, host_is_superhost, host_listings_count, host_has_profile_pic, host_identity_verified, latitude,
    longitude, room_type, accommodates, bathrooms, bedrooms, beds, amenities, price, minimum_nights, maximum_nights,
    maximum_nights_avg_ntm, has_availability, availability_30, availability_365, numeric_of_reviews, numeric_of_reviews_l30d,
    availability_eoy, numeric_of_reviews_ly, review_scores_accuracy, review_scores_cleanliness,
    review_scores_checkin, review_scores_communication, review_scores_location, review_scores_value, calculated_host_listings_count,
    calculated_host_listings_count_entire_homes, calculated_host_listings_count_private_rooms, calculated_host_listings_count_shared_rooms
    FROM {table_name} AS l
    WHERE EXISTS (
        SELECT 1 FROM {schema}.smartscore_review AS r WHERE r.listing_id = l.id
    )
    AND EXISTS (
        SELECT 1 FROM {schema}.smartscore_calendar AS c WHERE c.listing_id = l.id
    );
    """
    try:
        df = pg_hook.get_pandas_df(query)
        logger.info(f"Загружено строк: {len(df)}")
        return df
    except Exception as e:
        logger.error(f"Ошибка при загрузке: {e}")
        return pd.DataFrame()

def preprocess_data(schema="final_project", pg_conn_id="postgres_default"):
    
    pg_hook = PostgresHook(postgres_conn_id=pg_conn_id)
    logger.info(f"Используем соединение к БД: {pg_conn_id}")

    logger.info(f"Загрузка данных для предсказания...")
    df_all = load_city_listings(schema, pg_hook)

    df_clean = df_all.dropna(subset=['price'])
    df_clean.loc[:, 'price'] = pd.to_numeric(
        df_clean['price'].astype(str).str.replace('$', '', regex=False),
        errors='coerce'
    )
    df = df_clean.dropna(subset=['price']).copy()
    
    df['has_availability'] = df['has_availability'].fillna(False).astype(int)
    df['host_is_superhost'] = df['host_is_superhost'].fillna(False).astype(int)
    df['host_has_profile_pic'] = df['host_has_profile_pic'].fillna(False).astype(int)
    df['host_identity_verified'] = df['host_identity_verified'].fillna(False).astype(int)

    # создание признака number_amenities
    if 'amenities' in df.columns:
        df['number_amenities'] = df['amenities'].str.len()
        df = df.drop(columns=['amenities'], errors='ignore')
    
    X = df.copy()

    # загрузка preprocessor из S3
    s3 = boto3.client(
        's3',
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        endpoint_url='https://storage.yandexcloud.net', 
        region_name='ru-central1')

    # --- Загрузка preprocessor из S3 и инференс ---
    tmp_path = "/tmp/preprocessor.joblib"
    with open(tmp_path, "wb") as f:
        s3.download_fileobj(Bucket=S3_BUCKET, Key=PREP_KEY, Fileobj=f)
    preprocessor = joblib.load(tmp_path)
    
    X_encoded = preprocessor.transform(X.drop('id', axis = 1))
    feature_names = preprocessor.get_feature_names_out()

    df_encoded = pd.DataFrame(X_encoded, columns=feature_names)
    df_encoded = df_encoded.reset_index(drop=True)

    df_encoded['id'] = df['id'].reset_index(drop=True)

    logger.info(f"Предобработка завершена. Размерность: {df_encoded.shape}")
    return df_encoded
