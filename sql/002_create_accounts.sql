-- Apply after 001_create_schema.sql in the explicitly selected database.
CREATE TABLE `accounts` (
    `account_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `username` VARCHAR(50) CHARACTER SET ascii COLLATE ascii_general_ci NOT NULL,
    `email` VARCHAR(254) NOT NULL,
    `password_hash` VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    `role` VARCHAR(5) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT 'user',
    `is_active` BOOLEAN NOT NULL DEFAULT TRUE,
    `attendee_id` INT UNSIGNED NULL,
    `display_name` VARCHAR(150) NULL,
    `auth_version` BIGINT UNSIGNED NOT NULL DEFAULT 1,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`account_id`),
    CONSTRAINT `uq_accounts_username` UNIQUE (`username`),
    CONSTRAINT `uq_accounts_email` UNIQUE (`email`),
    CONSTRAINT `uq_accounts_attendee` UNIQUE (`attendee_id`),
    INDEX `idx_accounts_role_active` (`role`, `is_active`),
    CONSTRAINT `fk_accounts_attendee`
        FOREIGN KEY (`attendee_id`) REFERENCES `attendees` (`attendee_id`),
    CONSTRAINT `chk_accounts_role` CHECK (
        (`role` = 'admin' AND CHAR_LENGTH(`role`) = 5)
        OR (`role` = 'user' AND CHAR_LENGTH(`role`) = 4)
    ),
    CONSTRAINT `chk_accounts_active` CHECK (`is_active` IN (0, 1)),
    CONSTRAINT `chk_accounts_profile` CHECK (
        (`attendee_id` IS NOT NULL AND `display_name` IS NULL)
        OR (`attendee_id` IS NULL AND `role` = 'admin'
            AND `display_name` IS NOT NULL AND CHAR_LENGTH(TRIM(`display_name`)) > 0)
    )
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;
