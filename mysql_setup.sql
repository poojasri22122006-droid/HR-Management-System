-- Open this script in MySQL Workbench and execute it as an administrator.
-- Django will create the tables when you run manage.py migrate.
CREATE DATABASE IF NOT EXISTS hrms_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
-- Optional: create a dedicated local MySQL user instead of using root.
-- Change the example password BEFORE uncommenting and executing these lines:
-- CREATE USER 'hrms_user'@'localhost' IDENTIFIED BY 'CHANGE_THIS_PASSWORD';
-- GRANT ALL PRIVILEGES ON hrms_db.* TO 'hrms_user'@'localhost';
-- If using this account, set DB_USER=hrms_user and DB_PASSWORD in .env.
