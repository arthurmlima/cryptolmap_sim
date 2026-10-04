clear all
clc
close all

% Differential attack: NPCR and UACI between the cipher of the original image
% and the ciphers of images with one random pixel incremented by one.
% Run from this folder (Linux): matlab -batch main  (or open it in MATLAB)

% Model: "reference" = gcc/double implementation of the manuscript (common/main.cpp)
%        "board"     = bit-exact model of the HW/SW board (board_exact/)
MODEL = "reference";

% Select image (plane, baboon, couple, gray, lake, tank)
IMAGE = 'plane.tif';

num_simulations = 100;
rng(2024);                       % reproducible pixel choice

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
results_matrix = zeros(num_simulations, 4);
for sim = 1:num_simulations
    X = randi(Height);
    Y = randi(Width);
    Image2 = Image;
    Image2(X,Y) = mod(Image2(X,Y)+1,256);

    enc2 = cryptolmap_encrypt(Image2, MODEL);
    aux_b = enc2.cipher;

    % Differential analysis
    results = NPCR_and_UACI(aux_a,aux_b,0,255);
    npcr = results.npcr_score;
    uaci = results.uaci_score;
    results_matrix(sim, :) = [X, Y, npcr, uaci];
    fprintf('%3d/%d  pixel (%3d,%3d)  NPCR %.4f%%  UACI %.4f%%\n', sim, num_simulations, X, Y, 100*npcr, 100*uaci);
end

[~, name] = fileparts(IMAGE);
csv_filename = sprintf('results_%s_%s.csv', name, MODEL);
csvwrite(csv_filename, results_matrix);
fprintf('mean NPCR %.4f%%  mean UACI %.4f%%  -> %s\n', 100*mean(results_matrix(:,3)), 100*mean(results_matrix(:,4)), csv_filename);
disp('Simulation completed');
