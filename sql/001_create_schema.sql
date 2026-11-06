-- Schema cho ứng dụng Quản lý Sự kiện - Nhóm 13.
-- Yêu cầu MySQL 8.0.16 trở lên để các CHECK constraint được thực thi.
-- Script chỉ tạo database và bảng; không xóa hoặc thay đổi database hiện có.

CREATE DATABASE IF NOT EXISTS `event_management`
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;

USE `event_management`;

CREATE TABLE `venues` (
    `venue_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `name` VARCHAR(150) NOT NULL,
    `address` VARCHAR(255) NOT NULL,
    `capacity` INT UNSIGNED NOT NULL,
    `contact_phone` VARCHAR(20) NULL,
    `description` VARCHAR(500) NULL,
    `is_active` BOOLEAN NOT NULL DEFAULT TRUE,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`venue_id`),
    CONSTRAINT `uq_venues_name_address` UNIQUE (`name`, `address`),
    CONSTRAINT `chk_venues_capacity` CHECK (`capacity` > 0),
    CONSTRAINT `chk_venues_is_active` CHECK (`is_active` IN (0, 1))
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `events` (
    `event_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `venue_id` INT UNSIGNED NOT NULL,
    `title` VARCHAR(200) NOT NULL,
    `description` TEXT NULL,
    `start_at` DATETIME NOT NULL,
    `end_at` DATETIME NOT NULL,
    `capacity_limit` INT UNSIGNED NULL,
    `budget` DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
    `status` VARCHAR(20) NOT NULL DEFAULT 'draft',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`event_id`),
    INDEX `idx_events_venue_schedule`
        (`venue_id`, `status`, `start_at`, `end_at`),
    INDEX `idx_events_status_start` (`status`, `start_at`),
    CONSTRAINT `fk_events_venue`
        FOREIGN KEY (`venue_id`) REFERENCES `venues` (`venue_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `chk_events_time_range` CHECK (`end_at` > `start_at`),
    CONSTRAINT `chk_events_capacity_limit`
        CHECK (`capacity_limit` IS NULL OR `capacity_limit` > 0),
    CONSTRAINT `chk_events_budget` CHECK (`budget` >= 0),
    CONSTRAINT `chk_events_status`
        CHECK (`status` IN ('draft', 'scheduled', 'completed', 'cancelled'))
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `attendees` (
    `attendee_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `full_name` VARCHAR(150) NOT NULL,
    `email` VARCHAR(254) NOT NULL,
    `phone` VARCHAR(20) NULL,
    `organization` VARCHAR(150) NULL,
    `notes` VARCHAR(500) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`attendee_id`),
    CONSTRAINT `uq_attendees_email` UNIQUE (`email`)
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `registrations` (
    `registration_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `event_id` INT UNSIGNED NOT NULL,
    `attendee_id` INT UNSIGNED NOT NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'registered',
    `registered_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `check_in_at` DATETIME NULL,
    `notes` VARCHAR(500) NULL,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`registration_id`),
    CONSTRAINT `uq_registrations_event_attendee`
        UNIQUE (`event_id`, `attendee_id`),
    INDEX `idx_registrations_event_status` (`event_id`, `status`),
    INDEX `idx_registrations_attendee_status` (`attendee_id`, `status`),
    CONSTRAINT `fk_registrations_event`
        FOREIGN KEY (`event_id`) REFERENCES `events` (`event_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `fk_registrations_attendee`
        FOREIGN KEY (`attendee_id`) REFERENCES `attendees` (`attendee_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `chk_registrations_status`
        CHECK (`status` IN ('registered', 'cancelled', 'attended', 'absent')),
    CONSTRAINT `chk_registrations_check_in`
        CHECK (
            (`status` = 'attended' AND `check_in_at` IS NOT NULL)
            OR (`status` <> 'attended' AND `check_in_at` IS NULL)
        )
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `expense_categories` (
    `category_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `name` VARCHAR(100) NOT NULL,
    `description` VARCHAR(500) NULL,
    `is_active` BOOLEAN NOT NULL DEFAULT TRUE,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`category_id`),
    CONSTRAINT `uq_expense_categories_name` UNIQUE (`name`),
    CONSTRAINT `chk_expense_categories_is_active`
        CHECK (`is_active` IN (0, 1))
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `expenses` (
    `expense_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `event_id` INT UNSIGNED NOT NULL,
    `category_id` INT UNSIGNED NOT NULL,
    `description` VARCHAR(255) NOT NULL,
    `amount` DECIMAL(15, 2) NOT NULL,
    `expense_date` DATE NOT NULL,
    `payee` VARCHAR(150) NULL,
    `notes` VARCHAR(500) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`expense_id`),
    INDEX `idx_expenses_event_date` (`event_id`, `expense_date`),
    INDEX `idx_expenses_category` (`category_id`),
    CONSTRAINT `fk_expenses_event`
        FOREIGN KEY (`event_id`) REFERENCES `events` (`event_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `fk_expenses_category`
        FOREIGN KEY (`category_id`)
        REFERENCES `expense_categories` (`category_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `chk_expenses_amount` CHECK (`amount` > 0)
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `sponsors` (
    `sponsor_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `name` VARCHAR(150) NOT NULL,
    `contact_person` VARCHAR(150) NULL,
    `email` VARCHAR(254) NULL,
    `phone` VARCHAR(20) NULL,
    `address` VARCHAR(255) NULL,
    `notes` VARCHAR(500) NULL,
    `is_active` BOOLEAN NOT NULL DEFAULT TRUE,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`sponsor_id`),
    CONSTRAINT `uq_sponsors_name` UNIQUE (`name`),
    CONSTRAINT `chk_sponsors_is_active` CHECK (`is_active` IN (0, 1))
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `sponsorships` (
    `sponsorship_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `event_id` INT UNSIGNED NOT NULL,
    `sponsor_id` INT UNSIGNED NOT NULL,
    `amount` DECIMAL(15, 2) NOT NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'pledged',
    `benefits` VARCHAR(500) NULL,
    `received_at` DATETIME NULL,
    `notes` VARCHAR(500) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`sponsorship_id`),
    CONSTRAINT `uq_sponsorships_event_sponsor`
        UNIQUE (`event_id`, `sponsor_id`),
    INDEX `idx_sponsorships_event_status` (`event_id`, `status`),
    INDEX `idx_sponsorships_sponsor` (`sponsor_id`),
    CONSTRAINT `fk_sponsorships_event`
        FOREIGN KEY (`event_id`) REFERENCES `events` (`event_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `fk_sponsorships_sponsor`
        FOREIGN KEY (`sponsor_id`) REFERENCES `sponsors` (`sponsor_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `chk_sponsorships_amount` CHECK (`amount` > 0),
    CONSTRAINT `chk_sponsorships_status`
        CHECK (`status` IN ('pledged', 'received', 'cancelled')),
    CONSTRAINT `chk_sponsorships_received_at`
        CHECK (
            (`status` = 'received' AND `received_at` IS NOT NULL)
            OR (`status` IN ('pledged', 'cancelled')
                AND `received_at` IS NULL)
        )
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;

CREATE TABLE `email_logs` (
    `email_log_id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `event_id` INT UNSIGNED NOT NULL,
    `attendee_id` INT UNSIGNED NOT NULL,
    `email_type` VARCHAR(20) NOT NULL,
    `recipient_email` VARCHAR(254) NOT NULL,
    `subject` VARCHAR(255) NOT NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'pending',
    `error_message` VARCHAR(1000) NULL,
    `sent_at` DATETIME NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`email_log_id`),
    INDEX `idx_email_logs_event_type_status`
        (`event_id`, `email_type`, `status`),
    INDEX `idx_email_logs_attendee_created`
        (`attendee_id`, `created_at`),
    CONSTRAINT `fk_email_logs_event`
        FOREIGN KEY (`event_id`) REFERENCES `events` (`event_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `fk_email_logs_attendee`
        FOREIGN KEY (`attendee_id`) REFERENCES `attendees` (`attendee_id`)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT,
    CONSTRAINT `chk_email_logs_type`
        CHECK (`email_type` IN ('invitation', 'reminder')),
    CONSTRAINT `chk_email_logs_status`
        CHECK (`status` IN ('pending', 'sent', 'failed')),
    CONSTRAINT `chk_email_logs_result`
        CHECK (
            (`status` = 'pending'
                AND `sent_at` IS NULL
                AND `error_message` IS NULL)
            OR (`status` = 'sent'
                AND `sent_at` IS NOT NULL
                AND `error_message` IS NULL)
            OR (`status` = 'failed'
                AND `sent_at` IS NULL
                AND `error_message` IS NOT NULL)
        )
) ENGINE = InnoDB
  DEFAULT CHARACTER SET = utf8mb4
  COLLATE = utf8mb4_0900_ai_ci;
