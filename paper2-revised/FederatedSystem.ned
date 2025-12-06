//
// FederatedSystem.ned
//

import ned.DatarateChannel;

channel SimpleChannel extends DatarateChannel {
    datarate = 100Mbps;
    delay = 1ms;
}

module Client {
    parameters:
        double localTrainDelay @unit(s);
        double securityDelay @unit(s);
        double updateSize;
        double minAccuracy;
        @class(Client);
    gates:
        input port_in;   // for receiving GlobalModel
        output port_out; // for sending LocalUpdate
}

module Server {
    parameters:
        int numClients;
        double aggregationDelay @unit(s);
        @class(Server);
    gates:
        input port_in[3];   // receive from clients
        output port_out[3]; // send to clients
}

network FederatedSystem {
    parameters:
        int K = 3;  // runtime parameter (used in C++)

    submodules:
        server: Server {
            parameters:
                numClients = parent.K;
        }
        client[3]: Client {  // ← hardcoded (must match gate size)
            parameters:
                localTrainDelay = uniform(100ms, 500ms);
                securityDelay = 50ms;
                updateSize = 10000;
                minAccuracy = 0.8;
        }

    connections:
    for i = 0 .. 2 {
        server.port_out[i] --> SimpleChannel --> client[i].port_in;
        client[i].port_out --> SimpleChannel --> server.port_in[i];
    }
}