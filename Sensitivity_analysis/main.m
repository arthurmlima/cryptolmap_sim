clear all
clc
close all

% Key sensitivity: cipher with the diffusion initial condition x0'' perturbed.
% Run from this folder (Linux): matlab -batch main  (or open it in MATLAB)

% Model: "reference" = gcc/double implementation of the manuscript (common/main.cpp)
%        "board"     = bit-exact model of the HW/SW board (board_exact/)
MODEL = "reference";

% Perturbation of x0'' (manuscript: -1e-14 and +1e-14)
DELTA = -1e-14;

% Select image (plane, baboon, couple, gray, lake, tank)
IMAGE = 'plane.tif';

addpath(fullfile('..','common'));
Image = imread(fullfile('..','Images',IMAGE));
[Height,Width] = size(Image);

% Simulation 1
enc = cryptolmap_encrypt(Image, MODEL);
figure(1)
imshow(enc.plain);
figure(2)
imshow(enc.permuted);
figure(3)
imshow(enc.cipher);
aux_a = enc.cipher;

% Simulation 2
enc2 = cryptolmap_encrypt(Image, MODEL, 'DiffIcDelta', DELTA);
figure(4)
imshow(enc2.plain);
figure(5)
imshow(enc2.permuted);
figure(6)
imshow(enc2.cipher);
aux_b = enc2.cipher;

figure(7)
imshow(uint8(255*(aux_a ~= aux_b)));

% Sensitivity analysis
results = sensitivity(aux_a,aux_b,1,255);
