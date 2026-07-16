-- Vehicle Insurance & Warranty Claim Damage Assessment Platform
-- MySQL 8.x schema

CREATE DATABASE IF NOT EXISTS vehicle_claims
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE vehicle_claims;

-- Predefined pricing lookup: base repair cost per part + severity
-- This is what "estimate repair cost from predefined pricing" reads from.
CREATE TABLE IF NOT EXISTS pricing (
    id INT AUTO_INCREMENT PRIMARY KEY,
    part_name VARCHAR(100) NOT NULL,
    severity ENUM('minor', 'moderate', 'severe') NOT NULL,
    min_cost DECIMAL(10,2) NOT NULL,
    max_cost DECIMAL(10,2) NOT NULL,
    UNIQUE KEY uq_part_severity (part_name, severity)
) ENGINE=InnoDB;

-- Core claim record
CREATE TABLE IF NOT EXISTS claims (
    id INT AUTO_INCREMENT PRIMARY KEY,
    claim_uid VARCHAR(36) NOT NULL UNIQUE,          -- public-facing UUID
    policy_number VARCHAR(50) NOT NULL,
    claimant_name VARCHAR(150) NOT NULL,
    vehicle_reg_number VARCHAR(30) NOT NULL,
    image_path VARCHAR(255) NOT NULL,
    image_hash VARCHAR(64) NOT NULL,                -- perceptual hash (phash)
    image_sha256 VARCHAR(64) NOT NULL,               -- exact-duplicate check
    ai_raw_response JSON NULL,                       -- full Gemini response for audit
    total_estimated_cost DECIMAL(10,2) DEFAULT 0,
    confidence_score DECIMAL(5,2) DEFAULT 0,         -- 0-100
    decision ENUM('APPROVE','REVIEW','REJECT') NOT NULL DEFAULT 'REVIEW',
    fraud_score DECIMAL(5,2) DEFAULT 0,               -- 0-100, higher = riskier
    is_flagged_fraud BOOLEAN DEFAULT FALSE,
    status ENUM('PENDING','PROCESSED','ERROR') NOT NULL DEFAULT 'PENDING',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_policy (policy_number),
    INDEX idx_vehicle (vehicle_reg_number),
    INDEX idx_created (created_at)
) ENGINE=InnoDB;

-- Individual damaged parts detected per claim (1 claim -> many parts)
CREATE TABLE IF NOT EXISTS damage_parts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    claim_id INT NOT NULL,
    part_name VARCHAR(100) NOT NULL,
    severity ENUM('minor','moderate','severe') NOT NULL,
    description VARCHAR(255),
    estimated_cost DECIMAL(10,2) NOT NULL,
    part_confidence DECIMAL(5,2) DEFAULT 0,
    FOREIGN KEY (claim_id) REFERENCES claims(id) ON DELETE CASCADE,
    INDEX idx_claim (claim_id)
) ENGINE=InnoDB;

-- Perceptual hash store used purely for fast duplicate lookups across all claims
CREATE TABLE IF NOT EXISTS image_hashes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    claim_id INT NOT NULL,
    phash VARCHAR(64) NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    FOREIGN KEY (claim_id) REFERENCES claims(id) ON DELETE CASCADE,
    INDEX idx_phash (phash),
    INDEX idx_sha256 (sha256)
) ENGINE=InnoDB;

-- Audit trail of fraud signals raised for a claim
CREATE TABLE IF NOT EXISTS fraud_flags (
    id INT AUTO_INCREMENT PRIMARY KEY,
    claim_id INT NOT NULL,
    flag_type ENUM('DUPLICATE_IMAGE','METADATA_MISMATCH','MISSING_METADATA','SUSPICIOUS_TIMESTAMP','MANUAL') NOT NULL,
    details VARCHAR(500),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (claim_id) REFERENCES claims(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Seed predefined pricing (simplest implementation: flat lookup table, editable via SQL/admin later)
INSERT INTO pricing (part_name, severity, min_cost, max_cost) VALUES
('Front Bumper','minor',80,200),('Front Bumper','moderate',200,450),('Front Bumper','severe',450,900),
('Rear Bumper','minor',80,200),('Rear Bumper','moderate',200,450),('Rear Bumper','severe',450,900),
('Windshield','minor',100,250),('Windshield','moderate',250,500),('Windshield','severe',500,900),
('Headlight','minor',60,150),('Headlight','moderate',150,350),('Headlight','severe',350,600),
('Taillight','minor',50,120),('Taillight','moderate',120,280),('Taillight','severe',280,500),
('Door','minor',100,300),('Door','moderate',300,700),('Door','severe',700,1500),
('Fender','minor',90,220),('Fender','moderate',220,500),('Fender','severe',500,950),
('Hood','minor',120,300),('Hood','moderate',300,650),('Hood','severe',650,1300),
('Side Mirror','minor',40,100),('Side Mirror','moderate',100,220),('Side Mirror','severe',220,400),
('Wheel/Rim','minor',70,180),('Wheel/Rim','moderate',180,400),('Wheel/Rim','severe',400,800),
('Trunk','minor',100,280),('Trunk','moderate',280,600),('Trunk','severe',600,1200),
('Roof','minor',150,400),('Roof','moderate',400,900),('Roof','severe',900,2000),
('Windows','minor',80,180),('Windows','moderate',180,350),('Windows','severe',350,650),
('Undercarriage','minor',150,400),('Undercarriage','moderate',400,900),('Undercarriage','severe',900,2200)
ON DUPLICATE KEY UPDATE min_cost = VALUES(min_cost), max_cost = VALUES(max_cost);
